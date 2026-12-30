# Copyright 2019-21 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import exceptions, fields, models

ALLOWED_CONTINUE_METHODS = frozenset({"action_reconcile"})


class PurchaseUnreconciledExceededWiz(models.TransientModel):
    _name = "purchase.unreconciled.exceeded.wiz"
    _description = "Purchase Unreconciled Exceeded Wizard"

    purchase_id = fields.Many2one(
        comodel_name="purchase.order", readonly=True, string="Order Number"
    )
    exception_msg = fields.Text(readonly=True)
    origin_reference = fields.Reference(
        selection=[("purchase.order", "Purchase Order")],
        string="Object",
        readonly=True,
    )
    continue_method = fields.Char(readonly=True)

    def action_show(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Purchase unreconciled exceeded"),
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def button_continue(self):
        self.ensure_one()
        if self.continue_method not in ALLOWED_CONTINUE_METHODS:
            raise exceptions.ValidationError(self.env._("Unsupported continue method."))
        target = self.purchase_id or self.origin_reference
        if not target or target._name != "purchase.order":
            raise exceptions.ValidationError(self.env._("Invalid target record."))
        return getattr(
            target.with_context(bypass_unreconciled=True),
            self.continue_method,
        )()
