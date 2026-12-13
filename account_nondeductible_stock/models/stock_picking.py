# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    nondeductible_situation_id = fields.Many2one(
        "account.nondeductible.situation",
        string="Non Deductible Situation",
        check_company=True,
        help="Default situation of the moves of the transfer.",
    )
    nondeductible_move_count = fields.Integer(
        compute="_compute_nondeductible_move_count"
    )

    @api.depends("move_ids.nondeductible_move_id")
    def _compute_nondeductible_move_count(self):
        for picking in self:
            picking.nondeductible_move_count = len(
                picking.move_ids.nondeductible_move_id
            )

    def action_view_nondeductible_lines(self):
        self.ensure_one()
        return self.move_ids.nondeductible_move_id._nondeductible_action_lines()
