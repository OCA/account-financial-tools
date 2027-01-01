# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestAccountLockToDatePostedEntries(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.company.account_lock_to_date_check_posted_entries = True
        cls.account = cls.company_data["default_account_revenue"]
        cls.counterpart = cls.company_data["default_account_expense"]
        cls.other_account = cls.company_data["default_account_assets"]

    @classmethod
    def _create_move(cls, move_date, post=True):
        move = cls.env["account.move"].create(
            {
                "date": move_date,
                "journal_id": cls.company_data["default_journal_misc"].id,
                "line_ids": [
                    Command.create({"account_id": cls.account.id, "credit": 100.0}),
                    Command.create({"account_id": cls.counterpart.id, "debit": 100.0}),
                ],
            }
        )
        if post:
            move.action_post()
        return move

    def _set_unchecked(self, account, lock_to_date):
        self.company.account_lock_to_date_check_posted_entries = False
        account.lock_to_date = lock_to_date
        self.company.account_lock_to_date_check_posted_entries = True

    def test_setting_off(self):
        self._create_move("2900-01-10")
        self.company.account_lock_to_date_check_posted_entries = False
        self.account.lock_to_date = "2900-01-01"
        self.assertEqual(str(self.account.lock_to_date), "2900-01-01")

    def test_lock_to_date_before_posted_entry(self):
        move = self._create_move("2900-01-10")
        with self.assertRaisesRegex(ValidationError, move.name):
            self.account.lock_to_date = "2900-01-01"

    def test_lock_to_date_on_posted_entry_date(self):
        self._create_move("2900-01-10")
        with self.assertRaises(ValidationError):
            self.account.lock_to_date = "2900-01-10"

    def test_lock_to_date_after_posted_entry(self):
        self._create_move("2900-01-10")
        self.account.lock_to_date = "2900-01-11"
        self.assertEqual(str(self.account.lock_to_date), "2900-01-11")

    def test_draft_entry_ignored(self):
        self._create_move("2900-01-10", post=False)
        self.account.lock_to_date = "2900-01-01"
        self.assertEqual(str(self.account.lock_to_date), "2900-01-01")

    def test_other_account_ignored(self):
        self._create_move("2900-01-10")
        self.other_account.lock_to_date = "2900-01-01"
        self.assertEqual(str(self.other_account.lock_to_date), "2900-01-01")

    def test_move_later_or_remove(self):
        self._create_move("2900-01-10")
        self._set_unchecked(self.account, "2900-01-01")
        # Moving it later or removing it locks no more entries
        self.account.lock_to_date = "2900-01-05"
        self.account.lock_to_date = False
        self.assertFalse(self.account.lock_to_date)

    def test_move_earlier(self):
        self._create_move("2900-01-10")
        self._set_unchecked(self.account, "2900-01-05")
        with self.assertRaises(ValidationError):
            self.account.lock_to_date = "2900-01-01"

    def test_wizard_several_accounts(self):
        """The date is checked for each account: one of them with posted
        entries after it is enough to refuse it."""
        self._create_move("2900-01-10")
        accounts = self.other_account | self.account
        wizard = (
            self.env["update.account.lock.to.dates.wizard"]
            .with_context(active_model="account.account", active_ids=accounts.ids)
            .create({"lock_to_date": "2900-01-01"})
        )
        with self.assertRaises(ValidationError):
            wizard.action_update_lock_to_dates()
        self.assertFalse(self.other_account.lock_to_date)
