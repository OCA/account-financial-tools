# Copyright 2020-23 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _get_cogs_common_vals(self, line):
        vals = super()._get_cogs_common_vals(line)
        sale_line = line.sale_line_id or line.sale_line_ids
        if len(sale_line) == 1:
            vals["sale_line_id"] = sale_line.id
        return vals
