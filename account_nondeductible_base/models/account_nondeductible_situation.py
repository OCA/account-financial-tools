# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare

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
    adjust_vat = fields.Boolean(
        string="Adjust VAT",
        default=True,
        help="Swap the regular taxes for the non deductible taxes of the tax "
        "mapping in the adjustment entry. The non deductible taxes give how "
        "much of the VAT is not deducted, e.g. a tax leaving 50% of its VAT "
        "non deductible for a car with mixed use.",
    )
    self_invoice = fields.Boolean(
        string="Issue A Self-Invoice",
        help="Goods or services given away free of charge above the legal "
        "threshold: instead of the adjustment entry, the VAT is collected "
        "through a self-invoice issued to the company, with the sale taxes of "
        "the tax mapping (regular purchase tax to collected VAT). A closing "
        "entry reverses the self-invoice and books the VAT collected as a "
        "non deductible expense (expense account of the fiscal position).",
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
    expense_nondeductible_percent = fields.Float(
        string="Non Deductible Expense (%)",
        default=100.0,
        digits=(16, 2),
        help="Share of the expense, the non deductible VAT included, that is "
        "not deductible for the profit tax.",
    )
    monthly_cap = fields.Monetary(
        string="Deductible Monthly Cap",
        currency_field="currency_id",
        help="Deductible amount per month at most, e.g. the depreciation of "
        "a passenger car. Empty: no cap.",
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

    @api.constrains("self_invoice", "self_invoice_journal_id", "journal_id")
    def _check_self_invoice(self):
        for situation in self.filtered("self_invoice"):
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
        if not (self.adjust_vat or self.self_invoice):
            return self.env["account.tax"]
        tax_map = position.tax_map or {}
        return taxes.filtered(
            lambda t: t.amount_type != "fixed" and t.id not in tax_map
        )

    def get_unmapped_accounts(self, accounts):
        self.ensure_one()
        lines = self.fiscal_position_id.account_ids
        if not lines:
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
        if not self.monthly_cap:
            return amount
        cap = self.monthly_cap * months
        return max(min(amount, cap), -cap)

    def get_nondeductible_expense(self, amount, months=1):
        """Non deductible part of an expense ``amount`` over ``months``: the
        part above the cap, plus the non deductible percent of the rest."""
        self.ensure_one()
        capped = self.get_capped_amount(amount, months)
        deductible = capped * (100.0 - self.expense_nondeductible_percent) / 100.0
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
