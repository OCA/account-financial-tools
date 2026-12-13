# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.account_nondeductible_base.tests.common import nondeductible_tax


@tagged("post_install", "-at_install")
class TestInvoice(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tax = cls.company_data["default_tax_purchase"]
        cls.tax_account = cls.tax.invoice_repartition_line_ids.filtered(
            lambda r: r.repartition_type == "tax"
        ).account_id
        cls.expense = cls.company_data["default_account_expense"]
        cls.nd_expense = cls.expense.copy({"code": "999901"})
        cls.vat_expense = cls.expense.copy({"code": "999902"})
        cls.nd_tax = nondeductible_tax(cls.tax, cls.vat_expense, 50)
        cls.nd_tax.original_tax_ids = cls.tax
        cls.journal = cls.env["account.journal"].create(
            {"name": "Non deductible", "code": "ND", "type": "general"}
        )
        cls.position = cls.env["account.fiscal.position"].create(
            {
                "name": "Non deductible",
                "tax_ids": [Command.set(cls.nd_tax.ids)],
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
        cls.car = cls.env["account.nondeductible.situation"].create(
            {
                "name": "Car with mixed use",
                "expense_nondeductible_percent": 50,
                "journal_id": cls.journal.id,
                "fiscal_position_id": cls.position.id,
            }
        )
        cls.vat = 1000 * cls.tax.amount / 100

    def _bill(self, situation=None, move_type="in_invoice"):
        return self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": self.partner_a.id,
                "invoice_date": "2026-01-01",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Fuel",
                            "price_unit": 1000,
                            "account_id": self.expense.id,
                            "tax_ids": [Command.set(self.tax.ids)],
                            "nondeductible_situation_id": situation and situation.id,
                        }
                    )
                ],
            }
        )

    def _balance(self, move, account):
        return sum(
            move.line_ids.filtered(lambda ml: ml.account_id == account).mapped(
                "balance"
            )
        )

    def test_line_untouched(self):
        bill = self._bill()
        with Form(bill) as form:
            with form.invoice_line_ids.edit(0) as line_form:
                line_form.nondeductible_situation_id = self.car
        line = bill.invoice_line_ids
        self.assertEqual(line.nondeductible_situation_id, self.car)
        self.assertEqual(line.tax_ids, self.tax)
        self.assertEqual(line.account_id, self.expense)
        self.assertFalse(bill.nondeductible_warning)

    def test_no_situation_no_warning(self):
        """Without a situation the warning is empty, not the empty recordset
        (shown as "account.nondeductible.situation()" on every entry)."""
        bill = self._bill()
        self.assertIs(bill.invoice_line_ids.nondeductible_warning, False)
        self.assertFalse(bill.nondeductible_warning)

    def test_adjustment_entry(self):
        bill = self._bill(self.car)
        line = bill.invoice_line_ids
        bill.action_post()
        # The bill is booked as usual.
        self.assertEqual(line.tax_ids, self.tax)
        self.assertAlmostEqual(self._balance(bill, self.tax_account), self.vat)
        adjustment = bill.nondeductible_move_ids
        self.assertEqual(adjustment.state, "posted")
        self.assertEqual(adjustment.journal_id, self.journal)
        # The regular tax swapped for the 50% non deductible tax on the whole
        # base: half of the VAT stays deducted, half is an expense.
        # 3 base lines (the non deductible base split between the expense
        # account and its non deductible account) and 3 tax lines.
        self.assertEqual(len(adjustment.line_ids), 6)
        swapped = adjustment.line_ids.filtered(lambda ml: ml.tax_ids)
        self.assertEqual(swapped.tax_ids, self.tax | self.nd_tax)
        self.assertAlmostEqual(
            self._balance(adjustment, self.tax_account), -self.vat / 2
        )
        self.assertAlmostEqual(
            self._balance(adjustment, self.vat_expense), self.vat / 2
        )
        # Half of the expense moved to the non deductible account.
        self.assertEqual(self._balance(adjustment, self.nd_expense), 500)
        self.assertEqual(self._balance(adjustment, self.expense), -500)
        # Non deductible expense: half of the line and of its non deductible VAT.
        expected = (1000 + self.vat / 2) / 2
        self.assertAlmostEqual(line.nondeductible_amount, expected)
        situation_obj = self.env["account.nondeductible.situation"]
        expenses = situation_obj.get_nondeductible_expenses(
            self.env.company, "2026-01-01", "2026-01-31"
        )
        self.assertAlmostEqual(expenses[self.car], expected)

    def test_100_percent_tax(self):
        nd_tax_100 = nondeductible_tax(self.tax, self.vat_expense, 100)
        nd_tax_100.original_tax_ids = self.tax
        self.position.tax_ids = nd_tax_100
        bill = self._bill(self.car)
        bill.action_post()
        adjustment = bill.nondeductible_move_ids
        # The whole VAT is non deductible with a 100% non deductible tax.
        self.assertAlmostEqual(self._balance(adjustment, self.tax_account), -self.vat)
        self.assertAlmostEqual(self._balance(adjustment, self.vat_expense), self.vat)

    def test_action_lines(self):
        bill = self._bill(self.car)
        bill.action_post()
        self.assertEqual(bill.nondeductible_move_count, 1)
        action = bill.action_view_nondeductible_lines()
        lines = self.env["account.move.line"].search(action["domain"])
        self.assertEqual(lines.move_id, bill.nondeductible_move_ids)

    def test_reset_to_draft(self):
        bill = self._bill(self.car)
        bill.action_post()
        adjustment = bill.nondeductible_move_ids
        bill.button_draft()
        self.assertFalse(bill.nondeductible_move_ids)
        # Open period: the adjustment entry is cancelled, not deleted.
        self.assertEqual(adjustment.state, "cancel")
        bill.action_post()
        self.assertTrue(bill.nondeductible_move_ids)
        self.assertNotEqual(bill.nondeductible_move_ids, adjustment)

    def test_cancel_closed_period(self):
        bill = self._bill(self.car)
        bill.action_post()
        adjustment = bill.nondeductible_move_ids
        self.env.company.fiscalyear_lock_date = "2026-01-31"
        bill.invoice_line_ids._nondeductible_unbook()
        self.assertFalse(bill.nondeductible_move_ids)
        # Closed period: the adjustment entry is reversed.
        self.assertEqual(adjustment.state, "posted")
        self.assertTrue(adjustment.reversal_move_ids)

    def test_storno(self):
        self.env.company.account_storno = True
        bill = self._bill(self.car)
        bill.action_post()
        adjustment = bill.nondeductible_move_ids
        # The reversing lines are negative debits, nothing is credited.
        self.assertFalse(adjustment.line_ids.filtered("credit"))
        storno = adjustment.line_ids.filtered("is_storno")
        self.assertTrue(storno)
        self.assertTrue(all(line.debit < 0 for line in storno))
        self.assertAlmostEqual(
            self._balance(adjustment, self.tax_account), -self.vat / 2
        )
        self.assertEqual(self._balance(adjustment, self.nd_expense), 500)

    def test_storno_refund(self):
        self.env.company.account_storno = True
        refund = self._bill(self.car, move_type="in_refund")
        refund.action_post()
        adjustment = refund.nondeductible_move_ids
        # Against a refund the reversing lines are negative credits.
        self.assertFalse(adjustment.line_ids.filtered("debit"))
        self.assertEqual(self._balance(adjustment, self.nd_expense), -500)

    def test_refund(self):
        refund = self._bill(self.car, move_type="in_refund")
        refund.action_post()
        adjustment = refund.nondeductible_move_ids
        self.assertEqual(self._balance(adjustment, self.nd_expense), -500)
        self.assertAlmostEqual(
            self._balance(adjustment, self.tax_account), self.vat / 2
        )

    def test_no_journal(self):
        self.car.journal_id = False
        bill = self._bill(self.car)
        bill.action_post()
        self.assertFalse(bill.nondeductible_move_ids)

    def test_warning(self):
        other_tax = self.env["account.tax"].create(
            {"name": "Other", "amount": 5, "type_tax_use": "purchase"}
        )
        bill = self._bill(self.car)
        bill.invoice_line_ids.tax_ids = other_tax
        self.assertIn(other_tax.display_name, bill.nondeductible_warning)
