# Copyright 2026 NextERP Romania SRL
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models


class AccountAsset(models.Model):
    _inherit = "account.asset"

    nondeductible_situation_id = fields.Many2one(
        "account.nondeductible.situation",
        string="Non Deductible Situation",
        compute="_compute_nondeductible_situation_id",
        store=True,
        readonly=False,
        tracking=True,
        check_company=True,
        help="Gives the deductible monthly cap and the non deductible share "
        "of the depreciation. A change applies to the depreciation lines not "
        "posted yet. Starts from the profile.",
    )
    nondeductible_warning = fields.Char(compute="_compute_nondeductible_warning")
    nondeductible_move_count = fields.Integer(
        compute="_compute_nondeductible_move_count"
    )

    @api.depends("depreciation_line_ids.nondeductible_move_id")
    def _compute_nondeductible_move_count(self):
        for asset in self:
            asset.nondeductible_move_count = len(
                asset.depreciation_line_ids.nondeductible_move_id
            )

    def action_view_nondeductible_lines(self):
        self.ensure_one()
        moves = self.depreciation_line_ids.nondeductible_move_id
        return moves._nondeductible_action_lines(group_by=["date:month"])

    @api.depends("profile_id")
    def _compute_nondeductible_situation_id(self):
        for asset in self:
            asset.nondeductible_situation_id = (
                asset.profile_id.nondeductible_situation_id
                or asset.nondeductible_situation_id
            )

    @api.depends(
        "nondeductible_situation_id", "profile_id.account_expense_depreciation_id"
    )
    def _compute_nondeductible_warning(self):
        for asset in self:
            situation = asset.nondeductible_situation_id
            accounts = (
                situation.get_unmapped_accounts(
                    asset.profile_id.account_expense_depreciation_id
                )
                if situation
                else False
            )
            asset.nondeductible_warning = bool(accounts) and self.env._(
                "The situation %(situation)s has no non deductible account for "
                "%(accounts)s: the non deductible depreciation stays on it.",
                situation=situation.display_name,
                accounts=", ".join(accounts.mapped("display_name")),
            )
