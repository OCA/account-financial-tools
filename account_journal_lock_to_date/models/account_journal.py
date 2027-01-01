# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import format_date

JOURNAL_LOCK_TO_DATE_FIELDS = ["fiscalyear_lock_to_date", "period_lock_to_date"]


class AccountJournal(models.Model):
    _inherit = "account.journal"

    fiscalyear_lock_to_date = fields.Date(
        string="Lock To Date",
        help="No users, including Advisers, can edit accounts posterior "
        "to and inclusive of this date for this journal.",
    )
    period_lock_to_date = fields.Date(
        string="Lock To Date for Non-Advisers",
        help="Only users with the 'Adviser' role can edit accounts "
        "posterior to and inclusive of this date for this journal.",
    )

    def write(self, vals):
        self._check_no_posted_entry_from_lock_to_dates(vals)
        return super().write(vals)

    def _check_no_posted_entry_from_lock_to_dates(self, vals):
        """Refuse a lock to date when posted entries of the journal exist on
        or after it.

        Only when the date is set or moved earlier: moving it later or removing
        it cannot lock more entries, and the update wizard writes both lock to
        dates, even an unchanged one.
        """
        for field in JOURNAL_LOCK_TO_DATE_FIELDS:
            if field not in vals:
                continue
            lock_to_date = fields.Date.to_date(vals[field])
            if not lock_to_date:
                continue
            for journal in self:
                if not journal.company_id.journal_lock_to_date_check_posted_entries or (
                    journal[field] and journal[field] <= lock_to_date
                ):
                    continue
                entry = (
                    self.env["account.move"]
                    .sudo()
                    .search(
                        [
                            ("journal_id", "=", journal.id),
                            ("state", "=", "posted"),
                            ("date", ">=", lock_to_date),
                        ],
                        order="date, id",
                        limit=1,
                    )
                )
                if entry:
                    raise ValidationError(
                        self.env._(
                            "Accounting entries already exist beyond this period: "
                            "the %(lock_to_date)s of the journal %(journal)s cannot "
                            "be set to %(date)s, the entry %(entry)s is dated "
                            "%(entry_date)s.",
                            lock_to_date=self._fields[field]._description_string(
                                self.env
                            ),
                            journal=journal.display_name,
                            date=format_date(self.env, lock_to_date),
                            entry=entry.name,
                            entry_date=format_date(self.env, entry.date),
                        )
                    )
