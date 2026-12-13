# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare, float_is_zero

PERIOD_MONTHS = {"month": 1, "quarter": 3, "year": 12}
EXPENSE_TYPES = ("expense", "expense_depreciation", "expense_direct_cost")


class AccountNondeductibleSituation(models.Model):
    """Why a purchase, a stock exit or an asset is (partly) non deductible.

    It is set up once by the accountant; the user only picks the situation on
    the document. The document is never changed: the non deductible part is
    booked in a separate adjustment entry, in the journal of the situation,
    through its fiscal position:

    * its tax mapping gives the non deductible taxes: the regular tax is
      reversed and the non deductible tax booked instead on the same base, so
      the non deductible VAT, its accounts and tax grids come from the non
      deductible tax;
    * its account mapping gives the non deductible expense accounts, where
      the non deductible share of the expense is moved.

    It also gives the non deductible share of the expense for the profit tax
    and a monthly cap of the deductible amount (e.g. car depreciation).

    Three independent settings:

    * VAT (``vat_treatment``): deductible, non deductible, or collected
      through a self-invoice;
    * expense (``expense_treatment``, ``vat_expense_treatment``): what is not
      deductible for the profit tax, the expense and the non deductible VAT
      booked as an expense separately;
    * booking (``booking_mode``, ``move_expense_account``): an entry or only
      the profit tax report, and whether the expense is moved to its non
      deductible account.
    """

    _name = "account.nondeductible.situation"
    _description = "Non Deductible Situation"
    _order = "sequence, id"
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    fiscal_position_id = fields.Many2one(
        "account.fiscal.position",
        check_company=True,
        help="Tax mapping: the regular taxes and their non deductible taxes. "
        "Account mapping: the expense accounts and their non deductible "
        "accounts. Used in the adjustment entry; one fiscal position can "
        "serve several situations.",
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Adjustment Journal",
        check_company=True,
        domain=[("type", "=", "general")],
        help="Journal of the non deductible adjustment entries. Empty: no "
        "adjustment entry.",
    )
    # VAT: how the VAT of the document is treated.
    vat_treatment = fields.Selection(
        [
            ("deductible", "Deductible"),
            ("nondeductible", "Non Deductible"),
            ("self_invoice", "Collected Through A Self-Invoice"),
        ],
        string="VAT",
        required=True,
        default="nondeductible",
        help="Deductible: the VAT is not changed.\n"
        "Non Deductible: in the adjustment entry the regular taxes are swapped "
        "for the non deductible taxes of the tax mapping, which give how much "
        "of the VAT is not deducted (e.g. 50% for a car with mixed use).\n"
        "Collected Through A Self-Invoice: goods or services given away free "
        "of charge above the legal threshold; the VAT is collected through a "
        "self-invoice issued to the company, with the sale taxes of the tax "
        "mapping, and a closing entry books it as an expense.",
    )
    adjust_vat = fields.Boolean(
        string="Adjust VAT",
        compute="_compute_vat_flags",
        inverse="_inverse_vat_flags",
        store=True,
        help="Technical: the VAT is non deductible (see VAT).",
    )
    self_invoice = fields.Boolean(
        string="Issue A Self-Invoice",
        compute="_compute_vat_flags",
        inverse="_inverse_vat_flags",
        store=True,
        help="Technical: the VAT is collected through a self-invoice (see VAT).",
    )
    self_invoice_journal_id = fields.Many2one(
        "account.journal",
        string="Self-Invoice Journal",
        check_company=True,
        domain=[("type", "=", "sale")],
    )
    self_invoice_account_id = fields.Many2one(
        "account.account",
        string="Self-Invoice Income Account",
        check_company=True,
        help="Income account of the self-invoice lines, reversed by the "
        "closing entry, e.g. other operating income. Empty: the income "
        "account of the product, or of the journal.",
    )
    # Expense: how the expense is treated for the profit tax.
    expense_treatment = fields.Selection(
        [
            ("deductible", "Deductible"),
            ("limited", "Non Deductible Or Limited"),
        ],
        string="Expense",
        compute="_compute_expense_treatment",
        store=True,
        readonly=False,
        precompute=True,
        help="Deductible: the expense is deductible for the profit tax, "
        "whatever happens to the VAT.\n"
        "Non Deductible Or Limited: a percent of the expense is not "
        "deductible, and/or the deductible part is capped per month.",
    )
    expense_nondeductible_percent = fields.Float(
        string="Non Deductible Expense (%)",
        default=100.0,
        digits=(16, 2),
        help="Share of the expense that is not deductible for the profit tax.",
    )
    monthly_cap = fields.Monetary(
        string="Deductible Monthly Cap",
        currency_field="currency_id",
        help="Deductible amount per month at most, e.g. the depreciation of "
        "a passenger car. Empty: no cap.",
    )
    vat_expense_treatment = fields.Selection(
        [
            ("expense", "Like The Expense"),
            ("deductible", "Deductible"),
            ("nondeductible", "Non Deductible"),
        ],
        string="Non Deductible VAT For Profit Tax",
        required=True,
        default="expense",
        help="The non deductible VAT (or the VAT collected through a "
        "self-invoice) becomes an expense. For the profit tax it is:\n"
        "Like The Expense: deductible for the deductible share of the "
        "expense, non deductible for the rest.\n"
        "Deductible: always deductible, e.g. VAT not deductible for an "
        "expense that is deductible.\n"
        "Non Deductible: never deductible.",
    )
    # Booking: what is booked in the accounting.
    booking_mode = fields.Selection(
        [
            ("report", "Profit Tax Only"),
            ("entry", "Accounting Entry"),
        ],
        string="Booking",
        compute="_compute_booking_mode",
        store=True,
        readonly=False,
        precompute=True,
        help="Profit Tax Only: nothing is booked; the non deductible expense "
        "is only reported for the profit tax.\n"
        "Accounting Entry: the non deductible VAT and expense are booked in "
        "an adjustment entry (or a self-invoice and its closing entry).",
    )
    move_expense_account = fields.Boolean(
        string="Move The Non Deductible Expense",
        default=True,
        help="Move the non deductible share of the expense to its non "
        "deductible account (account mapping of the fiscal position), "
        "e.g. 6231 to 6231.ND.",
    )
    note = fields.Text()

    @api.constrains("expense_nondeductible_percent")
    def _check_percent(self):
        for situation in self:
            percent = situation.expense_nondeductible_percent
            if (
                float_compare(percent, 0, precision_digits=2) < 0
                or float_compare(percent, 100, precision_digits=2) > 0
            ):
                raise ValidationError(
                    self.env._("A percent must be between 0 and 100.")
                )

    @api.depends("vat_treatment")
    def _compute_vat_flags(self):
        for situation in self:
            situation.adjust_vat = situation.vat_treatment == "nondeductible"
            situation.self_invoice = situation.vat_treatment == "self_invoice"

    def _inverse_vat_flags(self):
        """Compatibility: the flags written (e.g. by a setup) give the
        treatment of the VAT."""
        for situation in self:
            if situation.self_invoice:
                situation.vat_treatment = "self_invoice"
            elif situation.adjust_vat:
                situation.vat_treatment = "nondeductible"
            else:
                situation.vat_treatment = "deductible"

    @api.depends("expense_nondeductible_percent", "monthly_cap")
    def _compute_expense_treatment(self):
        for situation in self:
            if float_is_zero(situation.monthly_cap, precision_digits=2) and (
                float_compare(
                    situation.expense_nondeductible_percent, 0, precision_digits=2
                )
                <= 0
            ):
                situation.expense_treatment = "deductible"
            else:
                situation.expense_treatment = "limited"

    @api.depends("journal_id")
    def _compute_booking_mode(self):
        for situation in self:
            situation.booking_mode = "entry" if situation.journal_id else "report"

    @api.onchange("vat_treatment")
    def _onchange_vat_treatment(self):
        if self.vat_treatment == "self_invoice":
            self.booking_mode = "entry"

    def _get_expense_percent(self):
        """Non deductible percent of the expense for the profit tax."""
        self.ensure_one()
        if self.expense_treatment == "deductible":
            return 0.0
        return self.expense_nondeductible_percent

    def _get_vat_expense_percent(self):
        """Non deductible percent, for the profit tax, of the non deductible
        VAT booked as an expense."""
        self.ensure_one()
        if self.vat_expense_treatment == "deductible":
            return 0.0
        if self.vat_expense_treatment == "nondeductible":
            return 100.0
        return self._get_expense_percent()

    def _has_entry(self):
        """Whether the situation books an entry."""
        self.ensure_one()
        return self.booking_mode == "entry" and bool(self.journal_id)

    @api.constrains("booking_mode", "vat_treatment")
    def _check_booking_mode(self):
        for situation in self:
            if (
                situation.vat_treatment == "self_invoice"
                and situation.booking_mode != "entry"
            ):
                raise ValidationError(
                    self.env._(
                        "The situation %(situation)s collects the VAT through a "
                        "self-invoice: its booking must be an accounting entry.",
                        situation=situation.display_name,
                    )
                )

    @api.constrains("vat_treatment", "self_invoice_journal_id", "journal_id")
    def _check_self_invoice(self):
        for situation in self.filtered(lambda s: s.vat_treatment == "self_invoice"):
            if not (situation.self_invoice_journal_id and situation.journal_id):
                raise ValidationError(
                    self.env._(
                        "The situation %(situation)s issues self-invoices: set "
                        "the self-invoice journal and the adjustment journal "
                        "(closing entries).",
                        situation=situation.display_name,
                    )
                )

    @api.constrains("fiscal_position_id")
    def _check_fiscal_position_accounts(self):
        """The fiscal position moves only the non deductible share of the
        expense. A mapping of another account (e.g. the deductible VAT to
        the non deductible VAT expense) would not apply to all its entries:
        it is refused, the non deductible taxes of the tax mapping give it."""
        for situation in self:
            lines = situation.fiscal_position_id.account_ids.filtered(
                lambda line: line.account_src_id.account_type not in EXPENSE_TYPES
            )
            if lines:
                raise ValidationError(
                    self.env._(
                        "The fiscal position of the situation %(situation)s can "
                        "map only expense accounts, not %(accounts)s. The "
                        "account of the non deductible VAT is given by the non "
                        "deductible tax of the tax mapping.",
                        situation=situation.display_name,
                        accounts=", ".join(lines.account_src_id.mapped("display_name")),
                    )
                )

    # Taxes and accounts, mapped by the fiscal position

    def map_taxes(self, taxes):
        """Non deductible taxes of ``taxes``. Only a fiscal position with a
        tax mapping changes them."""
        self.ensure_one()
        position = self.fiscal_position_id
        return position.map_tax(taxes) if position.tax_ids else taxes

    def get_unmapped_taxes(self, taxes):
        """Taxes without a non deductible tax in the fiscal position."""
        self.ensure_one()
        position = self.fiscal_position_id
        if self.vat_treatment == "deductible":
            return self.env["account.tax"]
        tax_map = position.tax_map or {}
        return taxes.filtered(
            lambda t: t.amount_type != "fixed" and t.id not in tax_map
        )

    def _map_expense_account(self, account):
        """Non deductible account of the expense ``account`` (account mapping
        of the fiscal position), or ``account`` when the situation does not
        move the expense."""
        self.ensure_one()
        if not self.move_expense_account:
            return account
        return self.fiscal_position_id.map_account(account)

    def get_unmapped_accounts(self, accounts):
        self.ensure_one()
        lines = self.fiscal_position_id.account_ids
        if not lines or not self.move_expense_account:
            return self.env["account.account"]
        return accounts - lines.account_src_id - lines.account_dest_id

    # Amounts

    @api.model
    def get_period_months(self, period):
        """Months of a period: ``month``, ``quarter`` or ``year``."""
        return PERIOD_MONTHS.get(period, 1)

    def get_capped_amount(self, amount, months=1):
        """``amount`` limited to the monthly cap over ``months``."""
        self.ensure_one()
        if not self.monthly_cap or self.expense_treatment == "deductible":
            return amount
        cap = self.monthly_cap * months
        return max(min(amount, cap), -cap)

    def get_nondeductible_expense(self, amount, months=1):
        """Non deductible part of an expense ``amount`` over ``months``: the
        part above the cap, plus the non deductible percent of the rest."""
        self.ensure_one()
        if self.expense_treatment == "deductible":
            return 0.0
        capped = self.get_capped_amount(amount, months)
        deductible = capped * (100.0 - self._get_expense_percent()) / 100.0
        return self.currency_id.round(amount - deductible)

    # Reporting

    @api.model
    def get_nondeductible_expenses(self, company, date_from, date_to):
        """Non deductible expenses of the period, by situation, from every
        document with a non deductible situation (vendor bills, stock exits,
        depreciation, ... depending on the installed modules).

        :return: {situation: amount}
        """
        result = defaultdict(float)
        for model_name in self.env.registry.descendants(
            ["account.nondeductible.mixin"], "_inherit"
        ):
            model = self.env[model_name]
            if model._abstract:
                continue
            groups = model._read_group(
                model._nondeductible_report_domain(company, date_from, date_to)
                + [("nondeductible_situation_id", "!=", False)],
                groupby=["nondeductible_situation_id"],
                aggregates=["nondeductible_amount:sum"],
            )
            for situation, amount in groups:
                result[situation] += amount
        return dict(result)
