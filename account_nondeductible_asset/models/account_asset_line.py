# Copyright 2026 NextERP Romania SRL
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models


class AccountAssetLine(models.Model):
    _name = "account.asset.line"
    _inherit = ["account.asset.line", "account.nondeductible.mixin"]

    nondeductible_situation_id = fields.Many2one(
        related="asset_id.nondeductible_situation_id", store=True
    )

    def _nondeductible_applies(self):
        self.ensure_one()
        return self.type == "depreciate"

    @api.model
    def _nondeductible_amount_depends(self):
        return super()._nondeductible_amount_depends() + [
            "amount",
            "type",
            "asset_id.method_period",
            "asset_id.nondeductible_situation_id.monthly_cap",
            "asset_id.nondeductible_situation_id.expense_nondeductible_percent",
            "asset_id.nondeductible_situation_id.expense_treatment",
        ]

    def _nondeductible_compute_amount(self):
        self.ensure_one()
        situation = self.nondeductible_situation_id
        if self.amount <= 0:
            return 0.0
        months = situation.get_period_months(self.asset_id.method_period)
        return situation.get_nondeductible_expense(self.amount, months)

    @api.model
    def _nondeductible_report_domain(self, company, date_from, date_to):
        return [
            ("company_id", "=", company.id),
            ("type", "=", "depreciate"),
            ("move_id", "!=", False),
            ("line_date", ">=", date_from),
            ("line_date", "<=", date_to),
        ]

    def _nondeductible_move_vals(self):
        self.ensure_one()
        return {
            "date": self.line_date,
            "ref": self.env._(
                "Non deductible - %(asset)s - %(line)s",
                asset=self.asset_id.name,
                line=self.name,
            ),
        }

    def _nondeductible_move_line_vals(self):
        """The non deductible depreciation moved to the non deductible
        expense account given by the fiscal position of the situation."""
        self.ensure_one()
        return self._nondeductible_reclass_vals(
            self.nondeductible_situation_id,
            self.asset_id.profile_id.account_expense_depreciation_id,
            self.nondeductible_amount,
            self.env._(
                "Non deductible depreciation - %(name)s", name=self.asset_id.name
            ),
            partner_id=self.asset_id.partner_id.id,
        )

    def _nondeductible_book(self):
        return super(
            AccountAssetLine, self.with_context(allow_asset_line_update=True)
        )._nondeductible_book()

    def _nondeductible_unbook(self):
        return super(
            AccountAssetLine, self.with_context(allow_asset_line_update=True)
        )._nondeductible_unbook()

    def create_move(self):
        res = super().create_move()
        # Booked with the values of its date: a later change of the
        # situation applies only to the lines still to come.
        self.filtered("move_id")._nondeductible_book()
        return res

    def unlink_move(self):
        self._nondeductible_unbook()
        return super().unlink_move()
