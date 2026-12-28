# Copyright 2021 ForgeFlow S.L. (http://www.forgeflow.com)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _reverse_moves(self, default_values_list=None, cancel=False):
        if self.env.context.get("account_move_reversal_keep_open"):
            # Flip the balances without syncing the taxes, as the standard
            # reversal does, so the lines are kept as on the original entry.
            return super(
                AccountMove, self.with_context(account_move_reversal_skip_sync=True)
            )._reverse_moves(default_values_list=default_values_list, cancel=False)
        return super()._reverse_moves(
            default_values_list=default_values_list, cancel=cancel
        )

    def write(self, vals):
        if self.env.context.get("account_move_reversal_skip_sync"):
            self = self.with_context(skip_invoice_sync=True)
        return super().write(vals)
