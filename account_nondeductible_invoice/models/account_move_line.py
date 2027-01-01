# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import api, models


class AccountMoveLine(models.Model):
    _name = "account.move.line"
    _inherit = ["account.move.line", "account.nondeductible.mixin"]

    def _nondeductible_applies(self):
        self.ensure_one()
        return self.display_type == "product" and self.move_id.is_purchase_document(
            include_receipts=True
        )

    def _nondeductible_base(self):
        return self.balance

    def _nondeductible_expense_account(self):
        return self.account_id

    def _nondeductible_get_taxes(self):
        # In a form the taxes are new records: use their origin.
        return self.tax_ids._origin

    def _nondeductible_line_vals(self):
        return {
            "name": self.env._(
                "Non deductible - %(name)s",
                name=self.name or self.product_id.name or "",
            ),
            "partner_id": self.partner_id.id,
            "product_id": self.product_id.id,
        }

    @api.model
    def _nondeductible_warning_depends(self):
        return super()._nondeductible_warning_depends() + ["tax_ids", "account_id"]

    @api.model
    def _nondeductible_amount_depends(self):
        return super()._nondeductible_amount_depends() + ["balance", "tax_ids"]

    @api.model
    def _nondeductible_report_domain(self, company, date_from, date_to):
        return [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
            ("display_type", "=", "product"),
        ]

    def _nondeductible_move_key(self):
        return self.move_id

    def _nondeductible_move_vals(self):
        move = self.move_id
        return {
            "date": move.date,
            "ref": self.env._("Non deductible - %(name)s", name=move.name),
            "partner_id": move.commercial_partner_id.id,
        }
