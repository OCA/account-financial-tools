# Copyright 2019-21 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from dateutil.relativedelta import relativedelta

from odoo import Command, exceptions, fields
from odoo.tests import Form, TransactionCase


class TestPurchaseUnreconciled(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.po_obj = cls.env["purchase.order"]
        cls.product_obj = cls.env["product.product"]
        cls.category_obj = cls.env["product.category"]
        cls.partner_obj = cls.env["res.partner"]
        cls.acc_obj = cls.env["account.account"]
        cls.company = cls.env.ref("base.main_company")
        cls.company.anglo_saxon_accounting = True
        cls.partner = cls.partner_obj.create({"name": "Test Vendor"})

        cls.accrual_acc = cls.acc_obj.create(
            {
                "name": "Accrued Expenses",
                "code": "219900",
                "account_type": "liability_current",
                "company_ids": [Command.set([cls.company.id])],
            }
        )
        cls.account_cogs = cls.acc_obj.create(
            {
                "name": "Cost of Goods Sold",
                "code": "509900",
                "account_type": "expense",
                "company_ids": [Command.set([cls.company.id])],
            }
        )
        cls.account_inventory = cls.acc_obj.create(
            {
                "name": "Inventory",
                "code": "119900",
                "account_type": "asset_current",
                "reconcile": False,
                "company_ids": [Command.set([cls.company.id])],
            }
        )
        cls.account_payable = cls.acc_obj.create(
            {
                "name": "Accounts Payable",
                "code": "219901",
                "account_type": "liability_payable",
                "reconcile": True,
                "company_ids": [Command.set([cls.company.id])],
            }
        )
        cls.partner.with_company(
            cls.company
        ).property_account_payable_id = cls.account_payable
        cls.general_journal = cls.env["account.journal"].create(
            {
                "name": "Purchase Accruals Journal",
                "code": "PACCJ",
                "type": "general",
                "company_id": cls.company.id,
            }
        )
        cls.purchase_journal = cls.env["account.journal"].create(
            {
                "name": "Vendor Bills",
                "code": "PBILL",
                "type": "purchase",
                "default_account_id": cls.account_cogs.id,
                "company_id": cls.company.id,
            }
        )
        cls.product_categ_avco = cls.category_obj.create(
            {
                "name": "Test Category AVCO",
                "property_cost_method": "average",
                "property_valuation": "real_time",
                "property_stock_valuation_account_id": cls.account_inventory.id,
                "property_account_expense_categ_id": cls.account_cogs.id,
                "property_stock_journal": cls.general_journal.id,
            }
        )
        cls.product = cls.product_obj.create(
            {
                "name": "Storable Product",
                "type": "consu",
                "is_storable": True,
                "standard_price": 100.0,
                "categ_id": cls.product_categ_avco.id,
            }
        )
        cls.service = cls.product_obj.create(
            {
                "name": "Service Product",
                "type": "service",
                "standard_price": 100.0,
                "purchase_method": "receive",
                "categ_id": cls.product_categ_avco.id,
            }
        )
        cls.company.purchase_lock_auto_reconcile = True
        cls.company.purchase_reconcile_account_id = cls.accrual_acc
        cls.company.purchase_reconcile_journal_id = cls.general_journal
        cls.company.purchase_reconcile_tolerance = 0.0

    def _create_po(self, product=None, qty=5.0, price_unit=100.0, currency=None):
        product = product or self.product
        vals = {
            "partner_id": self.partner.id,
            "order_line": [
                Command.create(
                    {
                        "product_id": product.id,
                        "name": product.name,
                        "product_qty": qty,
                        "price_unit": price_unit,
                        "product_uom_id": product.uom_id.id,
                        "date_planned": fields.Datetime.now(),
                        "tax_ids": [Command.clear()],
                    }
                )
            ],
        }
        if currency:
            vals["currency_id"] = currency.id
        return self.po_obj.create(vals)

    def _receive_po(self, po, qty=None):
        picking = po.picking_ids.filtered(
            lambda p: p.state not in ("done", "cancel")
            and p.picking_type_code == "incoming"
        )[:1]
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty if qty is None else qty
            move.picked = True
        res = picking.button_validate()
        if (
            isinstance(res, dict)
            and res.get("res_model") == "stock.backorder.confirmation"
        ):
            Form.from_action(self.env, res).save().process()

    def _create_bill(self, po, qty=None, price_unit=None, post=True):
        action = po.action_create_invoice()
        bill = self.env["account.move"].browse(action["res_id"])
        bill.invoice_date = fields.Date.context_today(po)
        for line in bill.invoice_line_ids:
            if qty is not None:
                line.quantity = qty
            if price_unit is not None:
                line.price_unit = price_unit
        if post:
            bill.action_post()
        return bill

    def test_01_receive_and_bill_matching(self):
        po = self._create_po(qty=5.0, price_unit=100.0)
        self.assertFalse(po.unreconciled)
        po.button_confirm()
        self.assertFalse(po.unreconciled)

        self._receive_po(po)
        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 500.0)

        # Draft bill does not resolve the discrepancy.
        bill = self._create_bill(po, post=False)
        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 500.0)

        bill.action_post()
        self.assertFalse(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 0.0)

        po.button_lock()
        self.assertTrue(po.locked)
        self.assertFalse(po.purchase_accrual_move_ids)

    def test_02_price_diff_bill_updates_valuation(self):
        """Bill at different price revalues stock move in Odoo 19; no false gap."""
        po = self._create_po(qty=5.0, price_unit=100.0)
        po.button_confirm()
        self._receive_po(po)
        self.assertEqual(po.amount_unreconciled, 500.0)

        self._create_bill(po, price_unit=99.0, post=True)
        self.assertFalse(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 0.0)
        self.assertFalse(self.account_inventory.reconcile)

    def test_03_search_unreconciled(self):
        po_draft = self._create_po(qty=2.0, price_unit=50.0)
        po_open = self._create_po(qty=5.0, price_unit=100.0)
        po_open.button_confirm()
        self._receive_po(po_open)
        po_billed = self._create_po(qty=3.0, price_unit=100.0)
        po_billed.button_confirm()
        self._receive_po(po_billed)
        self._create_bill(po_billed, post=True)

        self.assertIn(po_open, self.po_obj.search([("unreconciled", "=", True)]))
        self.assertNotIn(po_draft, self.po_obj.search([("unreconciled", "=", True)]))
        self.assertNotIn(po_billed, self.po_obj.search([("unreconciled", "=", True)]))

        self.assertIn(po_draft, self.po_obj.search([("unreconciled", "!=", True)]))
        self.assertIn(po_billed, self.po_obj.search([("unreconciled", "in", [False])]))
        self.assertIn(
            po_open, self.po_obj.search([("unreconciled", "not in", [False])])
        )

        with self.assertRaises(ValueError):
            po_open._search_unreconciled("=", "yes")
        with self.assertRaises(ValueError):
            po_open._search_unreconciled("in", [True, False])

    def test_04_action_reconcile_creates_accrual_and_delta(self):
        po = self._create_po(qty=7.0, price_unit=100.0)
        po.button_confirm()
        self._receive_po(po, qty=5.0)
        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 500.0)

        res = po.action_reconcile()
        self.assertEqual(res["res_model"], "account.move")
        self.assertEqual(len(po.purchase_accrual_move_ids), 1)
        accrual_move = po.purchase_accrual_move_ids
        self.assertEqual(accrual_move.state, "posted")
        self.assertEqual(
            accrual_move.line_ids.filtered(
                lambda line: line.account_id == self.accrual_acc
            ).credit,
            500.0,
        )
        self.assertEqual(
            accrual_move.reversal_move_ids.date,
            accrual_move.date + relativedelta(days=1),
        )
        self.assertFalse(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 0.0)

        # Receiving 2 more units on same day surfaces only incremental delta (200).
        self._receive_po(po, qty=2.0)
        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 200.0)
        po.action_reconcile()
        self.assertEqual(len(po.purchase_accrual_move_ids), 2)
        self.assertFalse(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 0.0)

        # Posting full bill clears raw discrepancy even though accruals exist.
        self._create_bill(po, post=True)
        self.assertFalse(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 0.0)

    def test_05_partial_bill_and_prebill(self):
        po_partial = self._create_po(qty=5.0, price_unit=100.0)
        po_partial.button_confirm()
        self._receive_po(po_partial)
        self._create_bill(po_partial, qty=3.0, post=True)
        self.assertTrue(po_partial.unreconciled)
        self.assertEqual(po_partial.amount_unreconciled, 200.0)

        po_prebill = self._create_po(qty=5.0, price_unit=100.0)
        po_prebill.button_confirm()
        self._create_bill(po_prebill, qty=5.0, post=True)
        self.assertTrue(po_prebill.unreconciled)
        self.assertEqual(po_prebill.amount_unreconciled, -500.0)
        po_prebill.action_reconcile()
        accrual_move = po_prebill.purchase_accrual_move_ids
        self.assertEqual(
            accrual_move.line_ids.filtered(
                lambda line: line.account_id == self.accrual_acc
            ).debit,
            500.0,
        )
        self.assertFalse(po_prebill.unreconciled)

    def test_06_button_lock_auto_reconcile_and_missing_config(self):
        po1 = self._create_po(qty=5.0, price_unit=100.0)
        po2 = self._create_po(qty=2.0, price_unit=100.0)
        (po1 | po2).button_confirm()
        self._receive_po(po1)
        self._receive_po(po2)

        self.company.purchase_reconcile_account_id = False
        with self.assertRaises(exceptions.ValidationError):
            po1.button_lock()

        self.company.purchase_reconcile_account_id = self.accrual_acc
        (po1 | po2).button_lock()
        self.assertTrue(po1.locked)
        self.assertTrue(po2.locked)
        self.assertFalse(po1.unreconciled)
        self.assertFalse(po2.unreconciled)
        self.assertEqual(len(po1.purchase_accrual_move_ids), 1)
        self.assertEqual(len(po2.purchase_accrual_move_ids), 1)

    def test_07_tolerance_wizard_and_security(self):
        self.company.purchase_reconcile_tolerance = 10.0
        po = self._create_po(qty=5.0, price_unit=100.0)
        po.button_confirm()
        self._receive_po(po)

        res = po.button_lock()
        self.assertEqual(res["res_model"], "purchase.unreconciled.exceeded.wiz")
        self.assertFalse(po.locked)

        wiz = self.env["purchase.unreconciled.exceeded.wiz"].browse(res["res_id"])
        wiz.button_continue()
        self.assertTrue(po.locked)
        self.assertFalse(po.unreconciled)

        bad_wiz = self.env["purchase.unreconciled.exceeded.wiz"].create(
            {
                "purchase_id": po.id,
                "origin_reference": f"purchase.order,{po.id}",
                "continue_method": "unlink",
            }
        )
        with self.assertRaises(exceptions.ValidationError):
            bad_wiz.button_continue()

    def test_08_return_and_credit_note(self):
        po = self._create_po(qty=5.0, price_unit=100.0)
        po.button_confirm()
        self._receive_po(po)
        bill = self._create_bill(po, post=True)
        self.assertFalse(po.unreconciled)

        receipt = po.picking_ids.filtered(lambda p: p.state == "done")
        return_wiz = Form(
            self.env["stock.return.picking"].with_context(
                active_id=receipt.id, active_model="stock.picking"
            )
        ).save()
        with Form(return_wiz) as form:
            with form.product_return_moves.edit(0) as line:
                line.quantity = 2.0
        return_picking_action = return_wiz.action_create_returns()
        return_picking = self.env["stock.picking"].browse(
            return_picking_action["res_id"]
        )
        return_picking.action_assign()
        for move in return_picking.move_ids:
            move.quantity = 2.0
            move.picked = True
        return_picking.button_validate()

        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, -200.0)

        refund_action = (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=bill.ids)
            .create({"reason": "Return", "journal_id": bill.journal_id.id})
            .reverse_moves()
        )
        refund = self.env["account.move"].browse(refund_action["res_id"])
        refund.invoice_date = fields.Date.context_today(po)
        refund.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        ).quantity = 2.0
        refund.action_post()

        self.assertFalse(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 0.0)

    def test_09_service_line_and_manual_valuation_adjustment(self):
        po_service = self._create_po(product=self.service, qty=3.0, price_unit=100.0)
        po_service.button_confirm()
        po_service.order_line.qty_received = 3.0
        self.assertTrue(po_service.unreconciled)
        self.assertEqual(po_service.amount_unreconciled, 300.0)
        self._create_bill(po_service, qty=1.0, post=True)
        self.assertEqual(po_service.amount_unreconciled, 200.0)
        po_service.action_reconcile()
        self.assertFalse(po_service.unreconciled)

        # Manual stock valuation adjustment (qty matches, value differs) opens wizard.
        po_val = self._create_po(qty=2.0, price_unit=100.0)
        po_val.button_confirm()
        self._receive_po(po_val)
        self._create_bill(po_val, post=True)
        self.assertFalse(po_val.unreconciled)
        in_move = po_val.order_line.move_ids.filtered(lambda m: m.is_in)
        self.env["product.value"].create(
            {
                "move_id": in_move.id,
                "value": 250.0,
                "company_id": self.company.id,
            }
        )
        self.assertTrue(po_val.unreconciled)
        self.assertEqual(po_val.amount_unreconciled, 50.0)
        res = po_val.button_lock()
        self.assertEqual(res["res_model"], "account.accrued.orders.wizard")
        self.assertFalse(po_val.locked)

    def test_10_accrual_expired_or_reset_to_draft(self):
        po = self._create_po(qty=5.0, price_unit=100.0)
        po.button_confirm()
        self._receive_po(po)
        past_date = fields.Date.context_today(po) - relativedelta(days=5)
        po.with_context(writeoff_date=past_date).action_reconcile()
        # Reversal date (today - 4 days) already passed -> PO is unreconciled again.
        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 500.0)

        po.action_reconcile()
        self.assertFalse(po.unreconciled)
        latest_accrual = po.purchase_accrual_move_ids.sorted("date")[-1]
        posted_reversals = latest_accrual.reversal_move_ids.filtered(
            lambda m: m.state == "posted"
        )
        if posted_reversals:
            posted_reversals.button_draft()
        latest_accrual.button_draft()
        self.assertTrue(po.unreconciled)
        self.assertEqual(po.amount_unreconciled, 500.0)

    def test_11_view_actions(self):
        po = self._create_po(qty=5.0, price_unit=100.0)
        po.button_confirm()
        self._receive_po(po)
        bill = self._create_bill(po, qty=3.0, post=True)
        po.action_reconcile()

        bill_action = po.action_view_unreconciled()
        self.assertEqual(bill_action["res_model"], "account.move.line")
        expected_line = bill.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        )
        self.assertEqual(bill_action["domain"], [("id", "in", expected_line.ids)])

        accrual_action = po.action_view_accrual_moves()
        self.assertEqual(accrual_action["res_model"], "account.move")
        expected_moves = (
            po.purchase_accrual_move_ids
            | po.purchase_accrual_move_ids.reversal_move_ids
        )
        self.assertEqual(set(accrual_action["domain"][0][2]), set(expected_moves.ids))
