# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import api, fields, models


class StockMove(models.Model):
    _name = "stock.move"
    _inherit = ["stock.move", "account.nondeductible.mixin"]

    nondeductible_situation_id = fields.Many2one(
        compute="_compute_nondeductible_situation_id",
        store=True,
        readonly=False,
    )

    @api.depends("picking_id.nondeductible_situation_id")
    def _compute_nondeductible_situation_id(self):
        for move in self:
            if move.picking_id:
                move.nondeductible_situation_id = (
                    move.picking_id.nondeductible_situation_id
                )
            else:
                move.nondeductible_situation_id = move.nondeductible_situation_id

    def _nondeductible_applies(self):
        self.ensure_one()
        return bool(self._nondeductible_expense_account())

    def _nondeductible_expense_account(self):
        """Account of the expense: of the destination of an exit, of the
        source of a return. A localization with its own stock accounts
        overrides it."""
        self.ensure_one()
        return (
            self.location_dest_id.valuation_account_id
            or self.location_id.valuation_account_id
        )

    def _nondeductible_is_exit(self):
        """Whether the move takes the goods out to the expense (an exit), or
        back from it (a return)."""
        self.ensure_one()
        return bool(self.location_dest_id.valuation_account_id)

    def _nondeductible_base(self):
        """Value of the goods, positive for an exit, negative for a return."""
        self.ensure_one()
        if self.state != "done":
            return 0.0
        sign = 1 if self._nondeductible_is_exit() else -1
        return abs(self.value) * sign

    def _nondeductible_get_taxes(self):
        """The VAT deducted on the purchase of the goods."""
        self.ensure_one()
        return self.product_id.supplier_taxes_id.filtered(
            lambda t: t.company_id == self.company_id
        )

    def _nondeductible_line_vals(self):
        return {
            "name": self.env._("Non deductible - %(name)s", name=self.product_id.name),
            "product_id": self.product_id.id,
        }

    @api.model
    def _nondeductible_warning_depends(self):
        return super()._nondeductible_warning_depends() + [
            "product_id",
            "location_id",
            "location_dest_id",
        ]

    @api.model
    def _nondeductible_amount_depends(self):
        return super()._nondeductible_amount_depends() + ["value", "state"]

    @api.model
    def _nondeductible_report_domain(self, company, date_from, date_to):
        return [
            ("company_id", "=", company.id),
            ("state", "=", "done"),
            ("date", ">=", date_from),
            ("date", "<=", f"{date_to} 23:59:59"),
        ]

    def _nondeductible_move_vals(self):
        self.ensure_one()
        return {
            # The date of the valuation entry (e.g. the accounting date of an
            # inventory adjustment), else of the move.
            "date": self.account_move_id.date
            or (self.date.date() if self.date else fields.Date.today()),
            "ref": self.env._("Non deductible - %(ref)s", ref=self.reference or ""),
            "partner_id": self._get_partner_id_for_valuation_lines(),
        }

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves.filtered(lambda m: m.state == "done")._nondeductible_book()
        return moves
