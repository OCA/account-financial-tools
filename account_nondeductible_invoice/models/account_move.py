# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    nondeductible_warning = fields.Text(compute="_compute_nondeductible_warning")
    nondeductible_move_ids = fields.Many2many(
        "account.move",
        string="Non Deductible Entries",
        compute="_compute_nondeductible_move_ids",
    )
    nondeductible_move_count = fields.Integer(compute="_compute_nondeductible_move_ids")

    @api.depends("invoice_line_ids.nondeductible_warning")
    def _compute_nondeductible_warning(self):
        for move in self:
            warnings = move.invoice_line_ids.filtered("nondeductible_warning").mapped(
                "nondeductible_warning"
            )
            move.nondeductible_warning = "\n".join(dict.fromkeys(warnings)) or False

    @api.depends("invoice_line_ids.nondeductible_move_id")
    def _compute_nondeductible_move_ids(self):
        for move in self:
            moves = move.invoice_line_ids.nondeductible_move_id
            move.nondeductible_move_ids = moves
            move.nondeductible_move_count = len(moves)

    def action_view_nondeductible_lines(self):
        self.ensure_one()
        return self.nondeductible_move_ids._nondeductible_action_lines()

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        posted.filtered(
            lambda m: m.is_purchase_document(include_receipts=True)
        ).invoice_line_ids._nondeductible_book()
        return posted

    def button_draft(self):
        res = super().button_draft()
        self.invoice_line_ids._nondeductible_unbook()
        return res

    def button_cancel(self):
        res = super().button_cancel()
        self.invoice_line_ids._nondeductible_unbook()
        return res
