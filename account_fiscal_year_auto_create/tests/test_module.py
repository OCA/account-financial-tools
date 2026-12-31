# Copyright (C) 2021 - Today: GRAP (http://www.grap.coop)
# @author: Sylvain LE GAL (https://twitter.com/legalsylvain)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import date

from odoo.tests import freeze_time

from odoo.addons.base.tests.common import BaseCommon


@freeze_time("2025-12-31")
class TestFiscalYear(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.AccountFiscalYear = cls.env["account.fiscal.year"]
        cls.company = cls.env["res.company"].create(
            {
                "name": "Demo Company (account_fiscal_year_auto_create)",
            }
        )

        cls.last_fiscal_year = cls.AccountFiscalYear.create(
            {
                "name": "FY 2025",
                "date_from": date(2025, 1, 1),
                "date_to": date(2025, 12, 31),
                "company_id": cls.company.id,
            }
        )

    def test_cron_auto_create(self):
        """It should create new fiscal year via cron and not duplicate"""
        # Step 1: Run cron -> should create one new fiscal year, on the last day
        old_fiscal_year_ids = self.AccountFiscalYear.search([]).ids
        with freeze_time("2025-12-30"):
            self.AccountFiscalYear.cron_auto_create()
        new_fy = self.AccountFiscalYear.search([("id", "not in", old_fiscal_year_ids)])
        self.assertFalse(new_fy, "The fiscal year does not end yet.")
        self.AccountFiscalYear.cron_auto_create()

        new_fy = self.AccountFiscalYear.search([("id", "not in", old_fiscal_year_ids)])
        self.assertEqual(len(new_fy), 1, "A new fiscal year should be created.")

        self.assertEqual(new_fy.name, "FY 2026")
        self.assertEqual(new_fy.date_from, date(2026, 1, 1))
        self.assertEqual(new_fy.date_to, date(2026, 12, 31))

        # Step 2: Run cron again -> should NOT create duplicate fiscal year
        new_ids = self.AccountFiscalYear.search([]).ids
        self.AccountFiscalYear.cron_auto_create()
        newer_fy = self.AccountFiscalYear.search([("id", "not in", new_ids)])
        self.assertFalse(newer_fy, "No new fiscal year should be created again.")
