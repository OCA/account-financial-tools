# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.account.tests import common


@tagged("post_install", "-at_install")
class TestJournalLockToDatePostedEntries(common.AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.company.journal_lock_to_date_check_posted_entries = True
        cls.journal = cls.company_data["default_journal_misc"]
        cls.other_journal = cls.company_data["default_journal_bank"]

    @classmethod
    def _create_move(cls, move_date, journal=None, post=True):
        move = cls.env["account.move"].create(
            {
                "date": move_date,
                "journal_id": (journal or cls.journal).id,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": cls.company_data[
                                "default_account_revenue"
                            ].id,
                            "credit": 100.0,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": cls.company_data[
                                "default_account_expense"
                            ].id,
                            "debit": 100.0,
                        }
                    ),
                ],
            }
        )
        if post:
            move.action_post()
        return move

    def _set_unchecked(self, journal, vals):
        self.company.journal_lock_to_date_check_posted_entries = False
        journal.write(vals)
        self.company.journal_lock_to_date_check_posted_entries = True

    def test_setting_off(self):
        self._create_move("2900-01-10")
        self.company.journal_lock_to_date_check_posted_entries = False
        self.journal.fiscalyear_lock_to_date = "2900-01-01"
        self.assertEqual(str(self.journal.fiscalyear_lock_to_date), "2900-01-01")

    def test_lock_to_date_before_posted_entry(self):
        move = self._create_move("2900-01-10")
        for field in ("fiscalyear_lock_to_date", "period_lock_to_date"):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValidationError, move.name):
                    self.journal[field] = "2900-01-01"

    def test_lock_to_date_on_posted_entry_date(self):
        self._create_move("2900-01-10")
        with self.assertRaises(ValidationError):
            self.journal.fiscalyear_lock_to_date = "2900-01-10"

    def test_lock_to_date_after_posted_entry(self):
        self._create_move("2900-01-10")
        self.journal.write(
            {
                "fiscalyear_lock_to_date": "2900-01-11",
                "period_lock_to_date": "2900-01-11",
            }
        )
        self.assertEqual(str(self.journal.period_lock_to_date), "2900-01-11")

    def test_draft_entry_ignored(self):
        self._create_move("2900-01-10", post=False)
        self.journal.fiscalyear_lock_to_date = "2900-01-01"
        self.assertEqual(str(self.journal.fiscalyear_lock_to_date), "2900-01-01")

    def test_other_journal_entry_ignored(self):
        self._create_move("2900-01-10", journal=self.other_journal)
        self.journal.fiscalyear_lock_to_date = "2900-01-01"
        with self.assertRaises(ValidationError):
            self.other_journal.fiscalyear_lock_to_date = "2900-01-01"

    def test_move_later_or_remove(self):
        self._create_move("2900-01-10")
        self._set_unchecked(self.journal, {"fiscalyear_lock_to_date": "2900-01-01"})
        # Moving it later or removing it locks no more entries
        self.journal.fiscalyear_lock_to_date = "2900-01-05"
        self.journal.fiscalyear_lock_to_date = False
        self.assertFalse(self.journal.fiscalyear_lock_to_date)

    def test_move_earlier(self):
        self._create_move("2900-01-10")
        self._set_unchecked(self.journal, {"fiscalyear_lock_to_date": "2900-01-05"})
        with self.assertRaises(ValidationError):
            self.journal.fiscalyear_lock_to_date = "2900-01-01"

    def _run_wizard(self, journals, vals):
        wizard = (
            self.env["update.journal.lock.to.dates.wizard"]
            .with_context(active_model="account.journal", active_ids=journals.ids)
            .create(vals)
        )
        wizard.action_update_lock_to_dates()

    def test_wizard_unchanged_lock_to_date(self):
        """The wizard writes both lock to dates: an unchanged one that already
        has posted entries after it is accepted."""
        self._create_move("2900-01-10")
        self._set_unchecked(self.journal, {"fiscalyear_lock_to_date": "2900-01-01"})
        self._run_wizard(
            self.journal,
            {
                "fiscalyear_lock_to_date": "2900-01-01",
                "period_lock_to_date": "2900-03-01",
            },
        )
        self.assertEqual(str(self.journal.period_lock_to_date), "2900-03-01")

    def test_wizard_several_journals(self):
        """The date is checked for each journal: one of them with posted
        entries after it is enough to refuse it."""
        self._create_move("2900-01-10", journal=self.other_journal)
        with self.assertRaises(ValidationError):
            self._run_wizard(
                self.journal | self.other_journal,
                {"fiscalyear_lock_to_date": "2900-01-01"},
            )
