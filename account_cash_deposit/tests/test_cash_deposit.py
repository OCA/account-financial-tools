# Copyright 2022 Akretion France (http://www.akretion.com/)
# @author: Alexis de Lattre <alexis.delattre@akretion.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import date, timedelta

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase


class TestAccountCashDeposit(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.ref("base.main_company")
        cls.currency = cls.company.currency_id
        cls.cash_journal = cls.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "=", cls.company.id)], limit=1
        )
        if not cls.cash_journal:
            cash_account = cls.env["account.account"].create(
                {
                    "name": "Test Cash Account",
                    "code": f"TESTCASH{cls.company.id}",
                    "account_type": "asset_cash",
                    "company_ids": [(6, 0, [cls.company.id])],
                }
            )
            cls.cash_journal = cls.env["account.journal"].create(
                {
                    "name": "Test Cash",
                    "code": f"TC{cls.company.id}",
                    "type": "cash",
                    "company_id": cls.company.id,
                    "default_account_id": cash_account.id,
                }
            )
        cls.bank_journal = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.company.id)], limit=1
        )
        cls.cash_unit_note = cls.env["cash.unit"].search(
            [("currency_id", "=", cls.currency.id), ("cash_type", "=", "note")],
            limit=1,
        )
        cls.cash_unit_coinroll = cls.env["cash.unit"].search(
            [("currency_id", "=", cls.currency.id), ("cash_type", "=", "coinroll")],
            limit=1,
        )
        cls.all_cash_units = cls.env["cash.unit"].search(
            [("currency_id", "=", cls.currency.id)]
        )
        cls.date = date.today()
        cls.yesterday = date.today() - timedelta(days=1)
        cls.deposit_seq = cls.env["ir.sequence"].search(
            [("code", "=", "account.cash.deposit")]
        )
        cls.order_seq = cls.env["ir.sequence"].search(
            [("code", "=", "account.cash.order")]
        )

    def test_cash_order(self):
        self.all_cash_units.write({"auto_create": "both"})
        order = (
            self.env["account.cash.deposit"]
            .with_context(default_operation_type="order")
            .create(
                {
                    "company_id": self.company.id,
                    "currency_id": self.currency.id,
                    "cash_journal_id": self.cash_journal.id,
                    "bank_journal_id": self.bank_journal.id,
                }
            )
        )
        self.assertEqual(len(order.line_ids), len(self.all_cash_units))
        self.assertEqual(order.state, "draft")
        self.assertTrue(order.name.startswith(self.order_seq.prefix))
        self.assertEqual(order.operation_type, "order")
        line_note = self.env["account.cash.deposit.line"].search(
            [
                ("cash_unit_id", "=", self.cash_unit_note.id),
                ("parent_id", "=", order.id),
            ]
        )
        line_note.write({"qty": 5})
        line_note = self.env["account.cash.deposit.line"].search(
            [
                ("cash_unit_id", "=", self.cash_unit_coinroll.id),
                ("parent_id", "=", order.id),
            ]
        )
        line_note.write({"qty": 2})
        total = (
            5 * self.cash_unit_note.total_value
            + 2 * self.cash_unit_coinroll.total_value
        )
        self.assertFalse(order.currency_id.compare_amounts(order.total_amount, total))
        order.confirm_order()
        self.assertEqual(order.state, "confirmed")
        self.assertEqual(len(order.line_ids), 2)
        wizard = (
            self.env["account.cash.order.reception"]
            .with_context(active_model="account.cash.deposit", active_id=order.id)
            .create({"date": self.yesterday, "order_id": order.id})
        )
        wizard.run()
        self.assertEqual(order.state, "done")
        self.assertEqual(order.date, self.yesterday)
        self.assertTrue(order.move_id)
        self.assertEqual(len(order.move_id.line_ids), 2)
        self.assertEqual(order.move_id.date, order.date)
        self.assertEqual(order.move_id.journal_id, order.cash_journal_id)
        self.assertEqual(order.move_id.ref, order.display_name)

    def test_cash_deposit(self):
        coin_amount = 12.42
        deposit = (
            self.env["account.cash.deposit"]
            .with_context(default_operation_type="deposit")
            .create(
                {
                    "company_id": self.company.id,
                    "currency_id": self.currency.id,
                    "cash_journal_id": self.cash_journal.id,
                    "bank_journal_id": self.bank_journal.id,
                    "coin_amount": coin_amount,
                    "line_ids": [
                        (0, 0, {"cash_unit_id": self.cash_unit_note.id, "qty": 3}),
                        (0, 0, {"cash_unit_id": self.cash_unit_coinroll.id, "qty": 6}),
                    ],
                }
            )
        )
        self.assertEqual(len(deposit.line_ids), 2)
        self.assertEqual(deposit.state, "draft")
        self.assertTrue(deposit.name.startswith(self.deposit_seq.prefix))
        self.assertEqual(deposit.operation_type, "deposit")
        total = (
            3 * self.cash_unit_note.total_value
            + 6 * self.cash_unit_coinroll.total_value
        ) + coin_amount
        self.assertFalse(
            deposit.currency_id.compare_amounts(deposit.total_amount, total)
        )
        deposit.validate()
        self.assertEqual(deposit.state, "done")
        self.assertTrue(deposit.move_id)
        self.assertEqual(len(deposit.move_id.line_ids), 2)
        self.assertEqual(deposit.move_id.date, deposit.date)
        self.assertEqual(deposit.move_id.journal_id, deposit.cash_journal_id)
        self.assertEqual(deposit.move_id.ref, deposit.display_name)

    def _create_deposit(self, **kwargs):
        vals = {
            "company_id": self.company.id,
            "currency_id": self.currency.id,
            "cash_journal_id": self.cash_journal.id,
            "bank_journal_id": self.bank_journal.id,
            "operation_type": "deposit",
        }
        vals.update(kwargs)
        return self.env["account.cash.deposit"].create(vals)

    def test_cash_unit_constraints_and_display(self):
        eur = self.env.ref("base.EUR")
        eur.write({"active": True, "position": "after"})
        with self.assertRaises(ValidationError):
            self.env["cash.unit"].create(
                {
                    "currency_id": self.currency.id,
                    "cash_type": "coinroll",
                    "value": 1.0,
                    "coinroll_qty": 0,
                }
            )
        int_before = self.env["cash.unit"].create(
            {
                "currency_id": self.currency.id,
                "cash_type": "note",
                "value": 100.0,
            }
        )
        self.currency.position = "before"
        self.assertIn(str(100), int_before.display_name)
        self.assertIn(self.currency.symbol, int_before.display_name)
        self.assertIn("x", self.cash_unit_coinroll.display_name)

        int_after = self.env["cash.unit"].create(
            {
                "currency_id": eur.id,
                "cash_type": "note",
                "value": 20.0,
            }
        )
        self.assertTrue(int_after.display_name.endswith(f"20 {eur.symbol}"))

        decimal_coin = self.env["cash.unit"].create(
            {
                "currency_id": self.currency.id,
                "cash_type": "coin",
                "value": 0.5,
            }
        )
        self.assertIn("0.50", decimal_coin.display_name)

    def test_cash_unit_name_search(self):
        unit_int = self.env["cash.unit"].create(
            {
                "currency_id": self.currency.id,
                "cash_type": "note",
                "value": 250.0,
            }
        )
        unit_dec = self.env["cash.unit"].create(
            {
                "currency_id": self.currency.id,
                "cash_type": "coin",
                "value": 0.75,
            }
        )
        domain = [("currency_id", "=", self.currency.id)]
        res_int = self.env["cash.unit"].name_search("250", domain=domain)
        self.assertIn(unit_int.id, [r[0] for r in res_int])

        res_dec = self.env["cash.unit"].name_search("0.75", domain=domain)
        self.assertIn(unit_dec.id, [r[0] for r in res_dec])

        res_invalid = self.env["cash.unit"].name_search("notanumber", domain=domain)
        self.assertEqual(res_invalid, [])

        lang = self.env["res.lang"]._lang_get(self.env.user.lang)
        lang.decimal_point = ","
        res_comma = self.env["cash.unit"].name_search("0,75", domain=domain)
        self.assertIn(unit_dec.id, [r[0] for r in res_comma])

        res_comma_bad = self.env["cash.unit"].name_search("notanumber", domain=domain)
        self.assertEqual(res_comma_bad, [])

    def test_deposit_constraints_and_errors(self):
        eur = self.env.ref("base.EUR")
        eur.active = True
        with self.assertRaises(ValidationError):
            self._create_deposit(currency_id=eur.id)

        eur_unit = self.env["cash.unit"].create(
            {
                "currency_id": eur.id,
                "cash_type": "note",
                "value": 10.0,
            }
        )
        with self.assertRaises(ValidationError):
            self._create_deposit(
                line_ids=[Command.create({"cash_unit_id": eur_unit.id, "qty": 1})]
            )

        empty_deposit = self._create_deposit(
            name="CUSTOM/DEPOSIT/1",
            date=self.yesterday,
            line_ids=[
                Command.create({"cash_unit_id": self.cash_unit_note.id, "qty": 0})
            ],
        )
        self.assertEqual(empty_deposit.name, "CUSTOM/DEPOSIT/1")
        with self.assertRaises(UserError):
            empty_deposit.validate()

        empty_line = self.env["account.cash.deposit.line"].new({"qty": 2})
        self.assertEqual(empty_line.subtotal, 0)

        deposit = self._create_deposit(
            date=self.yesterday,
            line_ids=[
                Command.create({"cash_unit_id": self.cash_unit_note.id, "qty": 1})
            ],
        )
        old_transfer = self.company.transfer_account_id
        self.company.transfer_account_id = False
        with self.assertRaises(UserError):
            deposit.validate()
        self.company.transfer_account_id = old_transfer

        deposit.validate()
        self.assertEqual(deposit.date, self.yesterday)
        with self.assertRaises(UserError):
            deposit.unlink()

    def test_backtodraft_and_reconcile(self):
        deposit = self._create_deposit(
            line_ids=[
                Command.create({"cash_unit_id": self.cash_unit_note.id, "qty": 2})
            ],
        )
        deposit.validate()
        self.assertFalse(deposit.is_reconcile)
        move = deposit.move_id
        deposit.backtodraft()
        self.assertEqual(deposit.state, "draft")
        self.assertFalse(move.exists())

        deposit.validate()
        transfer_line = deposit.move_id.line_ids.filtered(
            lambda ln: ln.account_id != self.cash_journal.default_account_id
        )
        counter_move = self.env["account.move"].create(
            {
                "journal_id": self.bank_journal.id,
                "date": deposit.date,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": transfer_line.account_id.id,
                            "debit": transfer_line.credit,
                            "credit": transfer_line.debit,
                            "currency_id": self.currency.id,
                            "amount_currency": -transfer_line.amount_currency,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": self.bank_journal.default_account_id.id,
                            "debit": transfer_line.debit,
                            "credit": transfer_line.credit,
                            "currency_id": self.currency.id,
                            "amount_currency": transfer_line.amount_currency,
                        }
                    ),
                ],
            }
        )
        counter_move.action_post()
        counter_line = counter_move.line_ids.filtered(
            lambda ln: ln.account_id == transfer_line.account_id
        )
        (transfer_line + counter_line).reconcile()
        self.assertTrue(deposit.is_reconcile)
        with self.assertRaises(UserError):
            deposit.backtodraft()

    def test_default_get_and_currency_change(self):
        eur = self.env.ref("base.EUR")
        eur.active = True
        if not self.bank_journal.bank_account_id:
            partner_bank = self.env["res.partner.bank"].create(
                {
                    "acc_number": "TEST-ACC-0001",
                    "partner_id": self.company.partner_id.id,
                }
            )
            self.bank_journal.bank_account_id = partner_bank
        other_bank_journals = self.env["account.journal"].search(
            [
                ("company_id", "=", self.company.id),
                ("type", "=", "bank"),
                ("id", "!=", self.bank_journal.id),
            ]
        )
        other_bank_journals.bank_account_id = False
        other_cash_journals = self.env["account.journal"].search(
            [
                ("company_id", "=", self.company.id),
                ("type", "=", "cash"),
                ("id", "!=", self.cash_journal.id),
            ]
        )
        other_cash_journals.write({"active": False})

        self.all_cash_units.write({"auto_create": "deposit"})
        defaults = (
            self.env["account.cash.deposit"]
            .with_context(default_operation_type="deposit")
            .default_get(
                [
                    "operation_type",
                    "cash_journal_id",
                    "bank_journal_id",
                    "company_id",
                    "currency_id",
                    "line_ids",
                ]
            )
        )
        self.assertEqual(defaults["cash_journal_id"], self.cash_journal.id)
        self.assertEqual(defaults["bank_journal_id"], self.bank_journal.id)
        self.assertTrue(defaults["line_ids"])

        rec = self.env["account.cash.deposit"].new(
            {
                "company_id": self.company.id,
                "currency_id": self.currency.id,
                "operation_type": "deposit",
            }
        )
        rec.currency_change()
        self.assertEqual(rec.cash_journal_id, self.cash_journal)
        self.assertEqual(len(rec.line_ids), len(self.all_cash_units))

        extra_cash_account = self.env["account.account"].create(
            {
                "name": "Extra Cash Account",
                "code": f"EXTCASH{self.company.id}",
                "account_type": "asset_cash",
                "company_ids": [Command.set([self.company.id])],
            }
        )
        self.env["account.journal"].create(
            {
                "name": "Extra Cash",
                "code": f"EC{self.company.id}",
                "type": "cash",
                "company_id": self.company.id,
                "default_account_id": extra_cash_account.id,
            }
        )
        rec.currency_change()
        self.assertFalse(rec.cash_journal_id)

        rec.currency_id = eur
        rec.currency_change()
        self.assertFalse(rec.cash_journal_id)

        eur_cash_account = self.env["account.account"].create(
            {
                "name": "EUR Cash Account",
                "code": f"EURCASH{self.company.id}",
                "account_type": "asset_cash",
                "company_ids": [Command.set([self.company.id])],
            }
        )
        eur_cash_journal = self.env["account.journal"].create(
            {
                "name": "EUR Cash",
                "code": f"EU{self.company.id}",
                "type": "cash",
                "company_id": self.company.id,
                "currency_id": eur.id,
                "default_account_id": eur_cash_account.id,
            }
        )
        rec.currency_change()
        self.assertEqual(rec.cash_journal_id, eur_cash_journal)

    def test_cash_order_reception_wizard_edge_cases(self):
        defaults = self.env["account.cash.order.reception"].default_get(
            ["order_id", "date"]
        )
        self.assertFalse(defaults.get("order_id"))

        order = self._create_deposit(
            operation_type="order",
            line_ids=[
                Command.create({"cash_unit_id": self.cash_unit_note.id, "qty": 1})
            ],
        )
        order.confirm_order()
        wizard = self.env["account.cash.order.reception"].create(
            {"order_id": order.id, "date": self.date + timedelta(days=1)}
        )
        with self.assertRaises(UserError):
            wizard.run()
