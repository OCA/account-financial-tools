# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from collections import defaultdict

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.sql import column_exists, create_column


class AccountNondeductibleMixin(models.AbstractModel):
    """A document with a non deductible situation.

    The situation never changes the document (taxes, accounts): its non
    deductible part is booked separately, in an adjustment entry, or for the
    goods given away above the legal threshold in a self-invoice and its
    closing entry. The document gives:

    * ``_nondeductible_base``, ``_nondeductible_expense_account`` and
      ``_nondeductible_get_taxes``: its expense, the account it is booked on
      and its purchase taxes; a localization overrides them to use its own
      accounts;
    * ``_nondeductible_move_vals`` and ``_nondeductible_move_key``: the
      header of the entries, and the documents sharing them;
    * ``_nondeductible_report_domain``: the documents booked in a period, for
      the profit tax return.
    """

    _name = "account.nondeductible.mixin"
    _description = "Non Deductible Mixin"

    nondeductible_situation_id = fields.Many2one(
        "account.nondeductible.situation",
        string="Non Deductible Situation",
        check_company=True,
        index="btree_not_null",
    )
    nondeductible_warning = fields.Char(compute="_compute_nondeductible_warning")
    nondeductible_currency_id = fields.Many2one(
        "res.currency", compute="_compute_nondeductible_currency_id"
    )
    nondeductible_amount = fields.Monetary(
        string="Non Deductible Amount",
        currency_field="nondeductible_currency_id",
        compute="_compute_nondeductible_amount",
        store=True,
        help="Part of the expense that is not deductible for the profit tax. "
        "Frozen when booked: a later change of the situation applies only to "
        "what is not booked yet.",
    )
    nondeductible_booked_amount = fields.Monetary(
        currency_field="nondeductible_currency_id", copy=False, readonly=True
    )
    nondeductible_booked = fields.Boolean(copy=False, readonly=True)
    nondeductible_move_id = fields.Many2one(
        "account.move",
        string="Non Deductible Entry",
        copy=False,
        readonly=True,
        index="btree_not_null",
        help="Adjustment entry, or self-invoice.",
    )
    nondeductible_closing_move_id = fields.Many2one(
        "account.move",
        string="Self-Invoice Closing Entry",
        copy=False,
        readonly=True,
        index="btree_not_null",
    )

    def _auto_init(self):
        """Create the columns of the computed fields before the ORM does: on
        an existing database they are empty for every record (no situation
        yet), and computing them on all the journal items or stock moves
        would take long."""
        if not self._abstract:
            for fname, column_type in (
                ("nondeductible_amount", "numeric"),
                ("nondeductible_situation_id", "int4"),
            ):
                field = self._fields.get(fname)
                if (
                    field
                    and field.store
                    and field.compute
                    and not column_exists(self.env.cr, self._table, fname)
                ):
                    create_column(self.env.cr, self._table, fname, column_type)
        return super()._auto_init()

    # Hooks

    def _nondeductible_applies(self):
        """Whether the situation concerns this document."""
        self.ensure_one()
        return True

    def _nondeductible_base(self):
        """Expense of the document, in company currency: positive when it
        books an expense, negative when it takes one back (a refund, a
        return)."""
        return 0.0

    def _nondeductible_expense_account(self):
        """Account of the expense of the document."""
        return self.env["account.account"]

    def _nondeductible_get_taxes(self):
        """Purchase taxes (VAT deducted) of the document."""
        return self.env["account.tax"]

    def _nondeductible_get_accounts(self):
        return self._nondeductible_expense_account()

    def _nondeductible_line_vals(self):
        """Common values of the lines booked for the document: ``name``,
        ``partner_id``, ``product_id``..."""
        self.ensure_one()
        return {"name": self.display_name}

    @api.model
    def _nondeductible_warning_depends(self):
        return ["nondeductible_situation_id"]

    @api.model
    def _nondeductible_amount_depends(self):
        return ["nondeductible_situation_id"]

    def _nondeductible_compute_amount(self):
        """The non deductible percent of the expense, plus the non deductible
        percent of its non deductible VAT booked as an expense (each set
        separately on the situation)."""
        self.ensure_one()
        situation = self.nondeductible_situation_id
        base = self._nondeductible_base()
        vat = self._nondeductible_vat(
            situation, base, self._nondeductible_get_taxes(), self.company_id
        )
        return self.company_id.currency_id.round(
            base * situation._get_expense_percent() / 100
            + vat * situation._get_vat_expense_percent() / 100
        )

    def _nondeductible_move_line_vals(self):
        """Lines of the adjustment entry."""
        self.ensure_one()
        return self._nondeductible_adjustment_vals(
            self.nondeductible_situation_id,
            self._nondeductible_expense_account(),
            self._nondeductible_base(),
            self._nondeductible_get_taxes(),
            **self._nondeductible_line_vals(),
        )

    def _nondeductible_move_vals(self):
        """Header of the adjustment entry: ``date``, ``ref``, ``partner_id``."""
        return {}

    def _nondeductible_direction(self):
        """1 when the document books an expense, -1 when it takes one back
        (a refund, a return): the lines of the adjustment entry against it
        reverse amounts of the document."""
        self.ensure_one()
        return -1 if self._nondeductible_base() < 0 else 1

    def _nondeductible_move_key(self):
        """Documents with the same key share one adjustment entry."""
        self.ensure_one()
        return self

    @api.model
    def _nondeductible_report_domain(self, company, date_from, date_to):
        """Domain of the documents booked in the period."""
        return [("id", "=", 0)]

    # Warning and amount

    @api.depends("company_id")
    def _compute_nondeductible_currency_id(self):
        for record in self:
            record.nondeductible_currency_id = record.company_id.currency_id

    @api.depends(lambda self: self._nondeductible_warning_depends())
    def _compute_nondeductible_warning(self):
        for record in self:
            record.nondeductible_warning = (
                bool(record.nondeductible_situation_id)
                and record._nondeductible_applies()
                and record._nondeductible_get_warning()
            ) or False

    def _nondeductible_get_warning(self):
        self.ensure_one()
        situation = self.nondeductible_situation_id
        messages = []
        taxes = situation.get_unmapped_taxes(self._nondeductible_get_taxes())
        if taxes:
            messages.append(
                self.env._(
                    "The situation %(situation)s has no non deductible tax for "
                    "%(taxes)s: its VAT stays deductible.",
                    situation=situation.display_name,
                    taxes=", ".join(taxes.mapped("display_name")),
                )
            )
        accounts = situation.get_unmapped_accounts(self._nondeductible_get_accounts())
        if accounts:
            messages.append(
                self.env._(
                    "The situation %(situation)s has no non deductible account "
                    "for %(accounts)s: the non deductible expense stays on it.",
                    situation=situation.display_name,
                    accounts=", ".join(accounts.mapped("display_name")),
                )
            )
        return " ".join(messages) or False

    @api.depends(
        lambda self: ["nondeductible_booked", "nondeductible_booked_amount"]
        + self._nondeductible_amount_depends()
    )
    def _compute_nondeductible_amount(self):
        for record in self:
            if record.nondeductible_booked:
                record.nondeductible_amount = record.nondeductible_booked_amount
            elif record.nondeductible_situation_id and record._nondeductible_applies():
                record.nondeductible_amount = record._nondeductible_compute_amount()
            else:
                record.nondeductible_amount = 0.0

    # Adjustment entry helpers

    @api.model
    def _nondeductible_reclass_vals(self, situation, account, amount, name, **kw):
        """Non deductible ``amount`` of an expense moved from ``account`` to
        its non deductible account (fiscal position of the situation); a
        negative amount (a return, a refund) the other way."""
        dest = situation._map_expense_account(account)
        if not account or dest == account or not amount:
            return []
        return [
            dict(kw, account_id=dest.id, name=name, balance=amount),
            dict(kw, account_id=account.id, name=name, balance=-amount),
        ]

    @api.model
    def _nondeductible_tax_split(self, situation, taxes):
        """``[(regular tax, non deductible tax)]``: the taxes swapped in the
        adjustment entry, on the whole base."""
        if situation.vat_treatment == "deductible":
            return []
        result = []
        for tax in taxes.filtered(lambda t: t.amount_type != "fixed"):
            nd_tax = situation.map_taxes(tax)
            if nd_tax != tax:
                result.append((tax, nd_tax))
        return result

    @api.model
    def _nondeductible_adjustment_vals(self, situation, account, base, taxes, **kw):
        """Adjustment entry of an expense ``base`` on ``account`` with the
        regular ``taxes``, in as few lines as possible (``kw``: common values
        of the lines, e.g. ``name``):

        * the base is booked back with the regular tax and again with the non
          deductible tax (fiscal position), so the tax lines, their accounts
          and grids come from the taxes;
        * the non deductible expense percent of the base goes to the non
          deductible account (fiscal position): the base booked with the non
          deductible tax goes there first, a remainder is moved without tax.

        A negative base (a return, a refund) books it the other way.
        """
        if not account or not base:
            return []
        currency = situation.currency_id
        dest = situation._map_expense_account(account)
        expense = 0.0
        if dest != account:
            expense = currency.round(base * situation._get_expense_percent() / 100)
        vals = []

        def line(acc, balance, tax=None):
            if not currency.is_zero(balance):
                vals.append(
                    dict(
                        kw,
                        account_id=acc.id,
                        balance=balance,
                        tax_ids=[Command.set(tax.ids if tax else [])],
                    )
                )

        for tax, nd_tax in self._nondeductible_tax_split(situation, taxes):
            line(account, -base, tax)
            on_dest = base if abs(expense) >= abs(base) else expense
            line(dest, on_dest, nd_tax)
            line(account, base - on_dest, nd_tax)
            expense -= on_dest
        line(dest, expense)
        line(account, -expense)
        return vals

    @api.model
    def _nondeductible_vat(self, situation, base, taxes, company):
        """Non deductible VAT of an expense ``base`` with the regular
        ``taxes``: the part of their non deductible taxes not deducted (tax
        lines out of the tax closing), or with a self-invoice the VAT
        collected, booked as an expense."""
        amount = 0.0
        rep_obj = self.env["account.tax.repartition.line"]
        for _tax, nd_tax in self._nondeductible_tax_split(situation, taxes):
            res = nd_tax.compute_all(
                abs(base), currency=company.currency_id, handle_price_include=False
            )
            vat = sum(
                line["amount"]
                for line in res["taxes"]
                if situation.self_invoice
                or not rep_obj.browse(
                    line["tax_repartition_line_id"]
                ).use_in_tax_closing
            )
            amount += vat if base > 0 else -vat
        return amount

    # Booking

    def _nondeductible_book(self):
        """Freeze the non deductible amount and book it: an adjustment entry,
        or a self-invoice and its closing entry."""
        records = self.filtered(
            lambda r: r.nondeductible_situation_id
            and not r.nondeductible_booked
            and r._nondeductible_applies()
        )
        for record in records:
            record.write(
                {
                    "nondeductible_booked_amount": record.nondeductible_amount,
                    "nondeductible_booked": True,
                }
            )
        groups = defaultdict(lambda: self.browse())
        for record in records.filtered(
            lambda r: r.nondeductible_situation_id._has_entry()
            and not r.nondeductible_move_id
        ):
            situation = record.nondeductible_situation_id
            groups[record._nondeductible_move_key(), situation] |= record
        for (_key, situation), group in groups.items():
            if situation.self_invoice:
                group._nondeductible_book_self_invoice()
            else:
                group._nondeductible_book_adjustment()

    def _nondeductible_entry_vals(self):
        first = self[0]
        return dict(
            first._nondeductible_move_vals(),
            journal_id=first.nondeductible_situation_id.journal_id.id,
            move_type="entry",
        )

    def _nondeductible_book_adjustment(self):
        lines = []
        for record in self:
            lines += record._nondeductible_move_line_vals()
        if not lines:
            return
        move_vals = self._nondeductible_entry_vals()
        move = (
            self.env["account.move"]
            .sudo()
            .create(dict(move_vals, line_ids=[Command.create(line) for line in lines]))
        )
        move = self._nondeductible_adjust_move(move)
        if move.company_id.account_storno:
            move = move._nondeductible_storno(
                move_vals, self[0]._nondeductible_direction()
            )
        move._post()
        self.nondeductible_move_id = move

    def _nondeductible_adjust_move(self, move):
        """Hook on the draft adjustment entry ``move`` of the documents
        ``self``, once its tax lines are computed: e.g. a localization books
        the non deductible VAT on its own account. Returns the entry."""
        return move

    def _nondeductible_income_account(self, journal):
        """Income account of the self-invoice line: of the situation, of the
        product or of the journal."""
        self.ensure_one()
        account = self.nondeductible_situation_id.self_invoice_account_id
        if account:
            return account
        vals = self._nondeductible_line_vals()
        product = self.env["product.product"].browse(vals.get("product_id"))
        if product:
            account = product._get_product_accounts().get("income")
            if account:
                return account
        return journal.default_account_id

    def _nondeductible_self_invoice_vat_account(self):
        """Expense account of the VAT collected by a self-invoice: the non
        deductible account of the expense (fiscal position of the
        situation)."""
        self.ensure_one()
        return self.nondeductible_situation_id._map_expense_account(
            self._nondeductible_expense_account()
        )

    def _nondeductible_book_self_invoice(self):
        """Goods or services given away above the legal threshold: the VAT
        is collected through a self-invoice issued to the company itself,
        with the sale taxes of the fiscal position of the situation. The
        closing entry takes the income back and books the VAT collected as
        a non deductible expense (account of the fiscal position); its
        receivable is reconciled with the self-invoice."""
        first = self[0]
        situation = first.nondeductible_situation_id
        journal = situation.self_invoice_journal_id
        company = first.company_id
        header = first._nondeductible_move_vals()
        lines = []
        for record in self:
            base = record._nondeductible_base()
            taxes = record._nondeductible_get_taxes()
            sale_taxes = situation.map_taxes(taxes) if taxes else taxes
            vals = record._nondeductible_line_vals()
            lines.append(
                {
                    "name": vals["name"],
                    "product_id": vals.get("product_id"),
                    "quantity": 1 if base >= 0 else -1,
                    "price_unit": abs(base),
                    "account_id": record._nondeductible_income_account(journal).id,
                    "tax_ids": [Command.set(sale_taxes.ids)],
                }
            )
        if not lines:
            return
        invoice = (
            self.env["account.move"]
            .sudo()
            .create(
                {
                    "move_type": "out_invoice",
                    "journal_id": journal.id,
                    "partner_id": company.partner_id.id,
                    "invoice_date": header.get("date"),
                    "date": header.get("date"),
                    "ref": header.get("ref"),
                    "invoice_line_ids": [Command.create(line) for line in lines],
                }
            )
        )
        invoice._post()
        # Closing entry: the self-invoice reversed (negative amounts on the
        # same side with storno accounting), then the VAT collected booked
        # as a non deductible expense.
        storno = company.account_storno
        expense_account = first._nondeductible_self_invoice_vat_account()
        closing_lines = [
            {
                "account_id": line.account_id.id,
                "name": self.env._("Reversal - %(name)s", name=line.name or ""),
                "partner_id": line.partner_id.id,
                "product_id": line.product_id.id,
                "balance": -line.balance,
                "is_storno": storno,
            }
            for line in invoice.line_ids
            if not company.currency_id.is_zero(line.balance)
        ]
        vat_lines = invoice.line_ids.filtered("tax_line_id")
        for line in vat_lines:
            name = self.env._("Non deductible VAT - %(name)s", name=invoice.name)
            closing_lines += [
                {
                    "account_id": expense_account.id,
                    "name": name,
                    "balance": -line.balance,
                },
                {
                    "account_id": line.account_id.id,
                    "name": name,
                    "balance": line.balance,
                },
            ]
        receivable = invoice.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        closing = (
            self.env["account.move"]
            .sudo()
            .with_context(skip_invoice_sync=True)
            .create(
                dict(
                    self._nondeductible_entry_vals(),
                    partner_id=company.partner_id.id,
                    line_ids=[Command.create(line) for line in closing_lines],
                )
            )
        )
        closing._post()
        (
            receivable
            | closing.line_ids.filtered(
                lambda line: line.account_id.account_type == "asset_receivable"
            )
        ).reconcile()
        self.write(
            {
                "nondeductible_move_id": invoice.id,
                "nondeductible_closing_move_id": closing.id,
            }
        )

    def _nondeductible_unbook(self):
        """Release the non deductible amount and cancel its entries when
        their period is still open, otherwise reverse them. The entries are
        kept: only the links are removed."""
        moves = (self.nondeductible_closing_move_id | self.nondeductible_move_id).sudo()
        self.filtered(
            lambda r: r.nondeductible_booked
            or r.nondeductible_move_id
            or r.nondeductible_closing_move_id
        ).write(
            {
                "nondeductible_booked": False,
                "nondeductible_move_id": False,
                "nondeductible_closing_move_id": False,
            }
        )
        moves.line_ids.filtered("reconciled").remove_move_reconcile()
        for move in moves:
            if move.state != "posted":
                move.button_cancel()
                continue
            try:
                with self.env.cr.savepoint():
                    move.button_draft()
                    move.button_cancel()
            except UserError:
                # Closed period (lock date): reverse at the first open date.
                move._reverse_moves(cancel=True)


class AccountMove(models.Model):
    _inherit = "account.move"

    def _nondeductible_action_lines(self, group_by=None):
        """Journal items of the adjustment entries ``self``."""
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "account.action_account_moves_all"
        )
        context = {"search_default_posted": 0}
        if group_by:
            context["group_by"] = group_by
        action.update(
            {
                "name": self.env._("Non Deductible Entries"),
                "domain": [("move_id", "in", self.ids)],
                "context": context,
            }
        )
        return action

    def _nondeductible_storno_line_vals(self, line):
        """Hook: more values of ``line`` kept by the storno rebuild of its
        adjustment entry, e.g. a localization's marks on the lines."""
        return {}

    def _nondeductible_storno(self, move_vals, direction):
        """With storno accounting, the lines of the adjustment entry that
        reverse amounts of the document (the regular base and VAT, the
        expense moved away) are booked as negative amounts on the same side
        instead of the opposite side.

        The tax lines are computed by the draft entry; it is booked again
        with all its lines as they are, the storno ones flagged, without
        computing the taxes again (as a reversal does)."""
        self.ensure_one()
        lines = []
        for line in self.line_ids:
            lines.append(
                {
                    "account_id": line.account_id.id,
                    "name": line.name,
                    "partner_id": line.partner_id.id,
                    "product_id": line.product_id.id,
                    "display_type": line.display_type,
                    "balance": line.balance,
                    "amount_currency": line.amount_currency,
                    "currency_id": line.currency_id.id,
                    "tax_ids": [Command.set(line.tax_ids.ids)],
                    "tax_tag_ids": [Command.set(line.tax_tag_ids.ids)],
                    "tax_repartition_line_id": line.tax_repartition_line_id.id,
                    "tax_base_amount": line.tax_base_amount,
                    "is_storno": line.balance * direction < 0,
                    **self._nondeductible_storno_line_vals(line),
                }
            )
        self.with_context(skip_invoice_sync=True).unlink()
        return (
            self.env["account.move"]
            .sudo()
            .with_context(skip_invoice_sync=True)
            .create(dict(move_vals, line_ids=[Command.create(vals) for vals in lines]))
        )
