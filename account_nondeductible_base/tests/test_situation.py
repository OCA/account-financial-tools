# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import nondeductible_tax


@tagged("post_install", "-at_install")
class TestSituation(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tax = cls.company_data["default_tax_purchase"]
        cls.expense = cls.company_data["default_account_expense"]
        cls.nd_expense = cls.expense.copy({"code": "999901"})
        cls.vat_expense = cls.expense.copy({"code": "999902"})
        cls.nd_tax_100 = nondeductible_tax(cls.tax, cls.vat_expense, 100)
        cls.nd_tax_50 = nondeductible_tax(cls.tax, cls.vat_expense, 50)
        cls.position = cls.env["account.fiscal.position"].create(
            {
                "name": "Non deductible",
                "account_ids": [
                    Command.create(
                        {
                            "account_src_id": cls.expense.id,
                            "account_dest_id": cls.nd_expense.id,
                        }
                    )
                ],
            }
        )
        cls.situation = cls.env["account.nondeductible.situation"].create(
            {
                "name": "Car with mixed use",
                "expense_nondeductible_percent": 50,
                "monthly_cap": 1500,
                "fiscal_position_id": cls.position.id,
            }
        )
        cls.mixin = cls.env["account.nondeductible.mixin"]

    def _map(self, nd_tax):
        nd_tax.original_tax_ids = self.tax
        self.position.tax_ids = nd_tax

    def test_split(self):
        self._map(self.nd_tax_50)
        self.assertEqual(self.situation.map_taxes(self.tax), self.nd_tax_50)
        split = self.mixin._nondeductible_tax_split(self.situation, self.tax)
        self.assertEqual(split, [(self.tax, self.nd_tax_50)])
        # The non deductible tax gives the non deductible VAT.
        vat = self.mixin._nondeductible_vat(
            self.situation, 1000, self.tax, self.env.company
        )
        self.assertAlmostEqual(vat, 1000 * self.tax.amount / 100 / 2)
        self._map(self.nd_tax_100)
        vat = self.mixin._nondeductible_vat(
            self.situation, 1000, self.tax, self.env.company
        )
        self.assertAlmostEqual(vat, 1000 * self.tax.amount / 100)
        self.situation.adjust_vat = False
        self.assertFalse(self.mixin._nondeductible_tax_split(self.situation, self.tax))

    def test_unmapped(self):
        situation = self.situation
        income = self.company_data["default_account_revenue"]
        self.assertEqual(situation.get_unmapped_accounts(self.expense | income), income)
        self.assertEqual(situation.get_unmapped_taxes(self.tax), self.tax)
        self._map(self.nd_tax_100)
        self.assertFalse(situation.get_unmapped_taxes(self.tax))
        situation.adjust_vat = False
        self.assertFalse(situation.get_unmapped_taxes(self.tax))

    def test_amounts(self):
        situation = self.situation
        # 3000 a month: 1500 above the cap, half of the rest non deductible.
        self.assertEqual(situation.get_capped_amount(3000), 1500)
        self.assertEqual(situation.get_nondeductible_expense(3000), 2250)
        # Over 2 months the cap is 3000.
        self.assertEqual(situation.get_nondeductible_expense(3000, months=2), 1500)
        situation.monthly_cap = 0
        self.assertEqual(situation.get_nondeductible_expense(3000), 1500)

    def test_period_months(self):
        situation_obj = self.env["account.nondeductible.situation"]
        self.assertEqual(situation_obj.get_period_months("quarter"), 3)
        self.assertEqual(situation_obj.get_period_months("year"), 12)

    def test_fiscal_position_expense_accounts_only(self):
        vat_account = self.company_data["default_account_tax_purchase"]
        other = self.env["account.fiscal.position"].create(
            {
                "name": "Other",
                "account_ids": [
                    Command.create(
                        {
                            "account_src_id": vat_account.id,
                            "account_dest_id": self.nd_expense.id,
                        }
                    )
                ],
            }
        )
        with self.assertRaises(ValidationError):
            self.situation.fiscal_position_id = other

    def test_percent(self):
        with self.assertRaises(ValidationError):
            self.situation.expense_nondeductible_percent = 120
