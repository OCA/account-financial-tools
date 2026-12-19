# Copyright 2026 ACSONE SA/NV
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase


class TestLockToDatePostedEntries(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env["res.company"].create(
            {"name": "Lock To Date Company", "lock_to_date_check_posted_entries": True}
        )
        cls.branch = cls.env["res.company"].create(
            {"name": "Lock To Date Branch", "parent_id": cls.company.id}
        )
        cls.journals = {
            journal_type: cls.env["account.journal"].create(
                {
                    "name": f"{journal_type} journal",
                    "code": f"T{journal_type[:3].upper()}",
                    "type": journal_type,
                    "company_id": cls.company.id,
                }
            )
            for journal_type in ("general", "sale", "purchase")
        }
        cls.account_debit = cls.env["account.account"].create(
            {
                "code": "LTD1",
                "name": "Debit",
                "account_type": "asset_current",
                "company_ids": [(6, 0, cls.company.ids)],
            }
        )
        cls.account_credit = cls.env["account.account"].create(
            {
                "code": "LTD2",
                "name": "Credit",
                "account_type": "income",
                "company_ids": [(6, 0, cls.company.ids)],
            }
        )

    @classmethod
    def _create_move(cls, date, journal_type="general", post=True, journal=None):
        move = cls.env["account.move"].create(
            {
                "journal_id": (journal or cls.journals[journal_type]).id,
                "date": date,
                "line_ids": [
                    (0, 0, {"account_id": cls.account_debit.id, "debit": 100}),
                    (0, 0, {"account_id": cls.account_credit.id, "credit": 100}),
                ],
            }
        )
        if post:
            move.action_post()
        return move

    def test_setting_off(self):
        self._create_move("2900-01-10")
        self.company.lock_to_date_check_posted_entries = False
        self.company.fiscalyear_lock_to_date = "2900-01-01"
        self.assertEqual(str(self.company.fiscalyear_lock_to_date), "2900-01-01")

    def test_lock_to_date_before_posted_entry(self):
        move = self._create_move("2900-01-10")
        for field in ("fiscalyear_lock_to_date", "hard_lock_to_date"):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValidationError, move.name):
                    self.company[field] = "2900-01-01"

    def test_lock_to_date_on_posted_entry_date(self):
        self._create_move("2900-01-10")
        with self.assertRaises(ValidationError):
            self.company.fiscalyear_lock_to_date = "2900-01-10"

    def test_lock_to_date_after_posted_entry(self):
        self._create_move("2900-01-10")
        self.company.write(
            {
                "fiscalyear_lock_to_date": "2900-01-11",
                "hard_lock_to_date": "2900-01-11",
            }
        )
        self.assertEqual(str(self.company.fiscalyear_lock_to_date), "2900-01-11")

    def test_draft_entry_ignored(self):
        self._create_move("2900-01-10", post=False)
        self.company.fiscalyear_lock_to_date = "2900-01-01"
        self.assertEqual(str(self.company.fiscalyear_lock_to_date), "2900-01-01")

    def test_sale_and_purchase_lock_to_dates(self):
        self._create_move("2900-01-10", "purchase")
        self._create_move("2900-02-10", "sale")
        # The sales lock to date only looks at the sales entries
        with self.assertRaises(ValidationError):
            self.company.sale_lock_to_date = "2900-02-01"
        self.company.sale_lock_to_date = "2900-02-11"
        with self.assertRaises(ValidationError):
            self.company.purchase_lock_to_date = "2900-01-01"
        self.company.purchase_lock_to_date = "2900-01-11"
        self.assertEqual(str(self.company.purchase_lock_to_date), "2900-01-11")

    def test_branch_entry(self):
        journal = self.env["account.journal"].create(
            {
                "name": "Branch journal",
                "code": "TBRA",
                "type": "general",
                "company_id": self.branch.id,
            }
        )
        self._create_move("2900-01-10", journal=journal)
        with self.assertRaises(ValidationError):
            self.company.fiscalyear_lock_to_date = "2900-01-01"

    def test_move_later_or_remove(self):
        self._create_move("2900-01-10")
        self.company.lock_to_date_check_posted_entries = False
        self.company.fiscalyear_lock_to_date = "2900-01-01"
        self.company.lock_to_date_check_posted_entries = True
        # Moving it later or removing it locks no more entries
        self.company.fiscalyear_lock_to_date = "2900-01-05"
        self.company.fiscalyear_lock_to_date = False
        self.assertFalse(self.company.fiscalyear_lock_to_date)

    def test_move_earlier(self):
        self._create_move("2900-01-10")
        self.company.lock_to_date_check_posted_entries = False
        self.company.fiscalyear_lock_to_date = "2900-01-05"
        self.company.lock_to_date_check_posted_entries = True
        with self.assertRaises(ValidationError):
            self.company.fiscalyear_lock_to_date = "2900-01-01"

    def test_wizard_unchanged_lock_to_date(self):
        """The wizard writes all the lock to dates: an unchanged one that
        already has posted entries after it is accepted."""
        self._create_move("2900-01-10")
        self.company.lock_to_date_check_posted_entries = False
        self.company.fiscalyear_lock_to_date = "2900-01-01"
        self.company.lock_to_date_check_posted_entries = True
        wizard = (
            self.env["account.update.lock_to_date"]
            .with_company(self.company)
            .create({"company_id": self.company.id})
        )
        wizard.write(
            {
                "fiscalyear_lock_to_date": "2900-01-01",
                "sale_lock_to_date": "2900-03-01",
            }
        )
        wizard.execute()
        self.assertEqual(str(self.company.sale_lock_to_date), "2900-03-01")

    def test_settings(self):
        self.company.lock_to_date_check_posted_entries = False
        settings = Form(self.env["res.config.settings"].with_company(self.company))
        settings.lock_to_date_check_posted_entries = True
        settings.save().execute()
        self.assertTrue(self.company.lock_to_date_check_posted_entries)
