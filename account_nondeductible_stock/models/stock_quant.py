# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import api, fields, models


class StockQuant(models.Model):
    _inherit = "stock.quant"

    nondeductible_situation_id = fields.Many2one(
        "account.nondeductible.situation",
        string="Non Deductible Situation",
        check_company=True,
        help="Situation of the inventory adjustment, e.g. an inventory loss "
        "that is not attributable.",
    )

    @api.model
    def _get_inventory_fields_write(self):
        return super()._get_inventory_fields_write() + ["nondeductible_situation_id"]

    def _get_inventory_move_values(
        self, qty, location_id, location_dest_id, *args, **kwargs
    ):
        vals = super()._get_inventory_move_values(
            qty, location_id, location_dest_id, *args, **kwargs
        )
        if self.nondeductible_situation_id:
            vals["nondeductible_situation_id"] = self.nondeductible_situation_id.id
        return vals

    def _apply_inventory(self, *args, **kwargs):
        res = super()._apply_inventory(*args, **kwargs)
        self.nondeductible_situation_id = False
        return res
