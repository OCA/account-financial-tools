# Copyright 2026 NextERP Romania SRL
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class AccountAssetProfile(models.Model):
    _inherit = "account.asset.profile"

    nondeductible_situation_id = fields.Many2one(
        "account.nondeductible.situation",
        string="Non Deductible Situation",
        check_company=True,
        help="Default situation of the assets of this profile.",
    )
