# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    account_lock_to_date_check_posted_entries = fields.Boolean(
        string="Check Posted Entries Before Locking An Account To A Date",
        help="Refuse to set a lock to date of an account, or to move it "
        "earlier, when posted entries on the account already exist on or "
        "after this date.",
    )
