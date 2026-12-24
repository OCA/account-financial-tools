# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    journal_lock_to_date_check_posted_entries = fields.Boolean(
        related="company_id.journal_lock_to_date_check_posted_entries",
        readonly=False,
    )
