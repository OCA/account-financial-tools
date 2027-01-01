# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import format_date


class AccountAccount(models.Model):
    _inherit = "account.account"

    lock_to_date = fields.Date(
        tracking=True,
        help="Lock account entries posterior to this date (included)",
    )

    def write(self, vals):
        self._check_no_posted_entry_from_lock_to_date(vals)
        return super().write(vals)

    def _check_no_posted_entry_from_lock_to_date(self, vals):
        """Refuse a lock to date when posted entries on the account exist on
        or after it.

        Only when the date is set or moved earlier: moving it later or removing
        it cannot lock more entries.
        """
        lock_to_date = fields.Date.to_date(vals.get("lock_to_date"))
        if not lock_to_date:
            return
        for account in self:
            # An account can be shared by several companies
            if not any(
                account.company_ids.mapped("account_lock_to_date_check_posted_entries")
            ) or (account.lock_to_date and account.lock_to_date <= lock_to_date):
                continue
            line = (
                self.env["account.move.line"]
                .sudo()
                .search(
                    [
                        ("account_id", "=", account.id),
                        ("parent_state", "=", "posted"),
                        ("date", ">=", lock_to_date),
                    ],
                    order="date, id",
                    limit=1,
                )
            )
            if line:
                raise ValidationError(
                    self.env._(
                        "Accounting entries already exist beyond this period: "
                        "the lock to date of the account %(account)s cannot be "
                        "set to %(date)s, the entry %(entry)s is dated "
                        "%(entry_date)s.",
                        account=account.display_name,
                        date=format_date(self.env, lock_to_date),
                        entry=line.move_id.name,
                        entry_date=format_date(self.env, line.date),
                    )
                )
