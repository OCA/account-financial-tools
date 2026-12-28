# Copyright 2021 ForgeFlow S.L. (http://www.forgeflow.com)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class AccountMoveReversal(models.TransientModel):
    _inherit = "account.move.reversal"

    def refund_moves_draft(self):
        """Create the reversal in draft, without reconciling it with the
        original entry, so it can be edited before being posted."""
        return self.with_context(account_move_reversal_keep_open=True).reverse_moves(
            is_modify=False
        )

    def reverse_moves(self, is_modify=False):
        if not is_modify or self.move_type != "entry":
            return super().reverse_moves(is_modify=is_modify)
        # The standard duplicate keeps only the product lines, as it is meant
        # for invoices: a journal entry is duplicated with all its lines.
        action = super().reverse_moves(is_modify=False)
        new_moves = self.env["account.move"]
        for move in self.move_ids:
            new_moves |= move.with_context(
                include_business_fields=True, skip_invoice_sync=True
            ).copy(self._modify_default_reverse_values(move))
        self.new_move_ids = new_moves
        action.pop("res_id", None)
        action.pop("domain", None)
        if len(new_moves) == 1:
            action.update({"view_mode": "form", "res_id": new_moves.id})
        else:
            action.update(
                {"view_mode": "list,form", "domain": [("id", "in", new_moves.ids)]}
            )
        return action
