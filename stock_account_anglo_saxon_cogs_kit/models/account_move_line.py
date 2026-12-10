# Copyright 2024 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    def _use_inventory_valuation(self):
        # A consumable kit made of components valued in real time gets their
        # COGS on customer invoices, and its vendor bills hit the stock
        # valuation account, like a storable kit
        return super()._use_inventory_valuation() or self._is_valued_consumable_kit()

    def _is_valued_consumable_kit(self):
        self.ensure_one()
        if not self.product_id or self.product_id.is_storable:
            return False
        moves = self.sale_line_ids.move_ids | self.purchase_line_id.move_ids
        return any(
            product.is_storable and product.valuation == "real_time"
            for product in moves.filtered(
                lambda m: m.bom_line_id.bom_id.type == "phantom"
            ).product_id
        )
