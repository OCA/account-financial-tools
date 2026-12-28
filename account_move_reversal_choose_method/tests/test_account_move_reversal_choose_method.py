# Copyright 2021 ForgeFlow S.L. (http://www.forgeflow.com)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import Command, fields
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestAccountMoveReversalChooseMethod(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.receivable = cls.company_data["default_account_receivable"]
        cls.revenue = cls.company_data["default_account_revenue"]
        cls.tax = cls.company_data["default_tax_sale"]
        cls.tax_rep_line = cls.tax.invoice_repartition_line_ids.filtered(
            lambda line: line.repartition_type == "tax"
        )

    def _create_entry(self, lines=None):
        if lines is None:
            lines = [
                {
                    "account_id": self.receivable.id,
                    "partner_id": self.partner_a.id,
                    "debit": 100.0,
                },
                {"account_id": self.revenue.id, "credit": 100.0},
            ]
        # Keep the lines as given, as an imported entry would be
        move = (
            self.env["account.move"]
            .with_context(skip_invoice_sync=True)
            .create(
                {
                    "move_type": "entry",
                    "date": fields.Date.today(),
                    "journal_id": self.company_data["default_journal_misc"].id,
                    "line_ids": [Command.create(vals) for vals in lines],
                }
            )
        )
        move.action_post()
        return move

    def _tax_line_vals(self, amount):
        return {
            "display_type": "tax",
            "account_id": self.tax_rep_line.account_id.id,
            "tax_repartition_line_id": self.tax_rep_line.id,
            "credit": amount,
        }

    def _create_entry_with_tax(self):
        """Tax line that differs from the one the tax would compute."""
        return self._create_entry(
            [
                {
                    "account_id": self.receivable.id,
                    "partner_id": self.partner_a.id,
                    "debit": 114.5,
                },
                {
                    "account_id": self.revenue.id,
                    "tax_ids": [Command.set(self.tax.ids)],
                    "credit": 100.0,
                },
                self._tax_line_vals(14.5),
            ]
        )

    def _create_entry_tax_only(self):
        """Tax line without base line, as for customs VAT."""
        return self._create_entry(
            [
                {
                    "account_id": self.receivable.id,
                    "partner_id": self.partner_a.id,
                    "debit": 14.5,
                },
                self._tax_line_vals(14.5),
            ]
        )

    def _balances(self, move, sign=1):
        return sorted(sign * balance for balance in move.line_ids.mapped("balance"))

    def _create_wizard(self, move):
        return (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=move.ids)
            .create(
                {
                    "journal_id": move.journal_id.id,
                    "date": fields.Date.today(),
                }
            )
        )

    def _receivable_line(self, move):
        return move.line_ids.filtered(lambda line: line.account_id == self.receivable)

    def test_reverse(self):
        move = self._create_entry()
        self._create_wizard(move).refund_moves()
        reversal = move.reversal_move_ids
        self.assertEqual(reversal.state, "posted")
        self.assertTrue(self._receivable_line(move).reconciled)

    def test_reverse_in_draft(self):
        move = self._create_entry()
        action = self._create_wizard(move).refund_moves_draft()
        reversal = move.reversal_move_ids
        self.assertEqual(action["res_id"], reversal.id)
        self.assertEqual(reversal.state, "draft")
        self.assertFalse(self._receivable_line(move).reconciled)
        reversal.action_post()
        self.assertEqual(reversal.state, "posted")

    def test_reverse_and_duplicate(self):
        move = self._create_entry()
        action = self._create_wizard(move).modify_moves()
        reversal = move.reversal_move_ids
        self.assertEqual(reversal.state, "posted")
        self.assertTrue(self._receivable_line(move).reconciled)
        duplicate = self.env["account.move"].browse(action["res_id"])
        self.assertNotIn(duplicate, move | reversal)
        self.assertEqual(duplicate.state, "draft")
        self.assertEqual(duplicate.move_type, "entry")
        self.assertEqual(
            sorted(duplicate.line_ids.mapped("balance")),
            sorted(move.line_ids.mapped("balance")),
        )

    def test_reverse_in_draft_keeps_tax_lines(self):
        for move in (self._create_entry_with_tax(), self._create_entry_tax_only()):
            self._create_wizard(move).refund_moves_draft()
            reversal = move.reversal_move_ids
            self.assertEqual(self._balances(reversal), self._balances(move, -1))
            reversal.action_post()
            self.assertEqual(reversal.state, "posted")

    def test_reverse_and_duplicate_keeps_tax_lines(self):
        for move in (self._create_entry_with_tax(), self._create_entry_tax_only()):
            action = self._create_wizard(move).modify_moves()
            duplicate = self.env["account.move"].browse(action["res_id"])
            self.assertEqual(self._balances(duplicate), self._balances(move))
            duplicate.action_post()
            self.assertEqual(duplicate.state, "posted")
