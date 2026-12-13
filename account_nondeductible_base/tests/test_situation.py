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

    def test_vat_treatment_flags(self):
        situation = self.situation
        self.assertEqual(situation.vat_treatment, "nondeductible")
        self.assertTrue(situation.adjust_vat)
        situation.vat_treatment = "deductible"
        self.assertFalse(situation.adjust_vat or situation.self_invoice)
        # The former flags still set the treatment (compatibility).
        situation.adjust_vat = True
        self.assertEqual(situation.vat_treatment, "nondeductible")
        situation.write(
            {
                "journal_id": self.company_data["default_journal_misc"].id,
                "self_invoice_journal_id": self.company_data["default_journal_sale"].id,
            }
        )
        situation.self_invoice = True
        self.assertEqual(situation.vat_treatment, "self_invoice")

    def test_vat_nondeductible_expense_deductible(self):
        """VAT not deductible, expense deductible: the swap of the taxes is
        booked, nothing is non deductible for the profit tax and the expense
        stays on its account."""
        self._map(self.nd_tax_100)
        situation = self.situation
        situation.write({"expense_treatment": "deductible", "monthly_cap": 1500})
        self.assertEqual(situation.get_nondeductible_expense(3000), 0)
        self.assertEqual(situation.get_capped_amount(3000), 3000)
        self.assertEqual(situation._map_expense_account(self.expense), self.nd_expense)
        vals = self.mixin._nondeductible_adjustment_vals(
            situation, self.expense, 1000, self.tax, name="Test"
        )
        # Base reversed with the regular tax and booked again with the non
        # deductible tax, nothing moved to the non deductible account.
        self.assertFalse([v for v in vals if v["account_id"] == self.nd_expense.id])
        self.assertEqual(len(vals), 2)
        # The non deductible VAT, an expense, follows the expense.
        self.assertEqual(situation._get_vat_expense_percent(), 0)
        situation.vat_expense_treatment = "nondeductible"
        self.assertEqual(situation._get_vat_expense_percent(), 100)

    def test_vat_deductible_expense_nondeductible(self):
        situation = self.situation
        situation.write(
            {"vat_treatment": "deductible", "expense_nondeductible_percent": 100}
        )
        self._map(self.nd_tax_100)
        self.assertFalse(self.mixin._nondeductible_tax_split(situation, self.tax))
        vals = self.mixin._nondeductible_adjustment_vals(
            situation, self.expense, 1000, self.tax, name="Test"
        )
        self.assertEqual(
            {(v["account_id"], v["balance"]) for v in vals},
            {(self.nd_expense.id, 1000), (self.expense.id, -1000)},
        )
        # The expense is not moved: no line at all.
        situation.move_expense_account = False
        self.assertFalse(
            self.mixin._nondeductible_adjustment_vals(
                situation, self.expense, 1000, self.tax, name="Test"
            )
        )

    def test_booking_mode(self):
        situation = self.situation
        self.assertEqual(situation.booking_mode, "report")
        self.assertFalse(situation._has_entry())
        journal = self.company_data["default_journal_misc"]
        situation.journal_id = journal
        self.assertEqual(situation.booking_mode, "entry")
        self.assertTrue(situation._has_entry())
        situation.booking_mode = "report"
        self.assertFalse(situation._has_entry())
        with self.assertRaises(ValidationError):
            situation.vat_treatment = "self_invoice"

    def test_expense_treatment_computed(self):
        situation = self.env["account.nondeductible.situation"].create(
            {"name": "VAT only", "expense_nondeductible_percent": 0}
        )
        self.assertEqual(situation.expense_treatment, "deductible")
        self.assertEqual(self.situation.expense_treatment, "limited")
