# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import Command
from odoo.tests import tagged

from odoo.addons.account_nondeductible_base.tests.common import nondeductible_tax
from odoo.addons.stock_account.tests.common import TestStockValuationCommon


@tagged("post_install", "-at_install")
class TestStock(TestStockValuationCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.loss_account = cls.env["account.account"].create(
            {"code": "658100", "name": "Losses", "account_type": "expense"}
        )
        cls.nd_loss_account = cls.loss_account.copy({"code": "658190"})
        cls.vat_expense = cls.env["account.account"].create(
            {"code": "635200", "name": "Non deductible VAT", "account_type": "expense"}
        )
        cls.tax = cls.env["account.tax"].create(
            {"name": "Purchase 20%", "amount": 20, "type_tax_use": "purchase"}
        )
        cls.vat_account = cls.env["account.account"].create(
            {"code": "445660", "name": "VAT", "account_type": "asset_current"}
        )
        (
            cls.tax.invoice_repartition_line_ids | cls.tax.refund_repartition_line_ids
        ).filtered(lambda r: r.repartition_type == "tax").account_id = cls.vat_account
        cls.product = cls.product_standard_auto
        cls.product.supplier_taxes_id = cls.tax
        cls.nd_tax = nondeductible_tax(cls.tax, cls.vat_expense, 100)
        cls.nd_tax.original_tax_ids = cls.tax
        cls.adj_journal = cls.env["account.journal"].create(
            {"name": "Non deductible", "code": "ND", "type": "general"}
        )
        cls.position = cls.env["account.fiscal.position"].create(
            {
                "name": "Non deductible",
                "tax_ids": [Command.set(cls.nd_tax.ids)],
                "account_ids": [
                    Command.create(
                        {
                            "account_src_id": cls.loss_account.id,
                            "account_dest_id": cls.nd_loss_account.id,
                        }
                    )
                ],
            }
        )
        cls.situation = cls.env["account.nondeductible.situation"].create(
            {
                "name": "Inventory loss",
                "expense_nondeductible_percent": 100,
                "journal_id": cls.adj_journal.id,
                "fiscal_position_id": cls.position.id,
            }
        )

    def _setup_loss(self):
        self.inventory_location.valuation_account_id = self.loss_account
        self._make_in_move(self.product, 10, unit_cost=10)

    def _move(self, qty, src, dest, situation=None):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.picking_type_out.id,
                "location_id": src.id,
                "location_dest_id": dest.id,
                "move_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom_qty": qty,
                            "location_id": src.id,
                            "location_dest_id": dest.id,
                            "nondeductible_situation_id": situation and situation.id,
                        }
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.move_ids.quantity = qty
        picking.move_ids.picked = True
        picking.button_validate()
        return picking.move_ids

    def _lines(self, move, account):
        return sum(
            move.nondeductible_move_id.line_ids.filtered(
                lambda ml: ml.account_id == account
            ).mapped("balance")
        )

    def _valuation(self, move, account):
        return move.account_move_id.line_ids.filtered(
            lambda ml: ml.account_id == account
        )

    def test_loss(self):
        self._setup_loss()
        move = self._move(
            2, self.stock_location, self.inventory_location, self.situation
        )
        self.assertFalse(move.nondeductible_warning)
        # The valuation entry is untouched.
        self.assertEqual(self._valuation(move, self.loss_account).debit, 20)
        self.assertEqual(move.nondeductible_move_id.state, "posted")
        self.assertEqual(self._lines(move, self.nd_loss_account), 20)
        self.assertEqual(self._lines(move, self.loss_account), -20)
        self.assertEqual(self._lines(move, self.vat_expense), 4)
        self.assertEqual(self._lines(move, self.vat_account), -4)
        self.assertEqual(move.nondeductible_amount, 24)
        picking = move.picking_id
        self.assertEqual(picking.nondeductible_move_count, 1)
        action = picking.action_view_nondeductible_lines()
        lines = self.env["account.move.line"].search(action["domain"])
        self.assertEqual(lines.move_id, move.nondeductible_move_id)
        situation_obj = self.env["account.nondeductible.situation"]
        day = move.date.date()
        expenses = situation_obj.get_nondeductible_expenses(self.company, day, day)
        self.assertEqual(expenses[self.situation], 24)

    def test_return(self):
        self._setup_loss()
        self._move(2, self.stock_location, self.inventory_location, self.situation)
        back = self._move(
            2, self.inventory_location, self.stock_location, self.situation
        )
        self.assertEqual(self._lines(back, self.nd_loss_account), -20)
        self.assertEqual(self._lines(back, self.vat_expense), -4)
        self.assertEqual(self._lines(back, self.vat_account), 4)
        self.assertEqual(back.nondeductible_amount, -24)

    def test_no_situation(self):
        self._setup_loss()
        move = self._move(2, self.stock_location, self.inventory_location)
        self.assertEqual(self._valuation(move, self.loss_account).debit, 20)
        self.assertFalse(move.nondeductible_move_id)

    def test_warning(self):
        self._setup_loss()
        self.position.account_ids.account_src_id = self.vat_expense
        move = self._move(
            2, self.stock_location, self.inventory_location, self.situation
        )
        self.assertIn(self.loss_account.display_name, move.nondeductible_warning)

    def test_inventory_adjustment(self):
        self._setup_loss()
        quant = self.env["stock.quant"].search(
            [
                ("product_id", "=", self.product.id),
                ("location_id", "=", self.stock_location.id),
            ]
        )
        quant.write(
            {"inventory_quantity": 7, "nondeductible_situation_id": self.situation.id}
        )
        quant.action_apply_inventory()
        move = self.env["stock.move"].search(
            [
                ("product_id", "=", self.product.id),
                ("is_inventory", "=", True),
            ],
            order="id desc",
            limit=1,
        )
        self.assertEqual(move.nondeductible_situation_id, self.situation)
        self.assertEqual(move.nondeductible_move_id.date, move.account_move_id.date)
        self.assertEqual(self._lines(move, self.vat_expense), 6)
        self.assertFalse(quant.exists().nondeductible_situation_id)

    def _check_self_invoice(self, storno):
        self.company.account_storno = storno
        self._setup_loss()
        sale_tax = self.env["account.tax"].create(
            {"name": "Sale 20%", "amount": 20, "type_tax_use": "sale"}
        )
        collected = self.env["account.account"].create(
            {
                "code": "442700",
                "name": "VAT collected",
                "account_type": "liability_current",
            }
        )
        (
            sale_tax.invoice_repartition_line_ids | sale_tax.refund_repartition_line_ids
        ).filtered(lambda r: r.repartition_type == "tax").account_id = collected
        sale_tax.original_tax_ids = self.tax
        position = self.env["account.fiscal.position"].create(
            {
                "name": "Gifts",
                "tax_ids": [Command.set(sale_tax.ids)],
                "account_ids": [
                    Command.create(
                        {
                            "account_src_id": self.loss_account.id,
                            "account_dest_id": self.vat_expense.id,
                        }
                    )
                ],
            }
        )
        sale_journal = self.env["account.journal"].create(
            {"name": "Self-invoices", "code": "AUTOF", "type": "sale"}
        )
        gifts = self.env["account.nondeductible.situation"].create(
            {
                "name": "Goods given free of charge above the threshold",
                "self_invoice": True,
                "self_invoice_journal_id": sale_journal.id,
                "journal_id": self.adj_journal.id,
                "fiscal_position_id": position.id,
            }
        )
        move = self._move(2, self.stock_location, self.inventory_location, gifts)
        invoice = move.nondeductible_move_id
        self.assertEqual(invoice.move_type, "out_invoice")
        self.assertEqual(invoice.partner_id, self.company.partner_id)
        self.assertEqual(invoice.state, "posted")
        self.assertEqual(invoice.amount_untaxed, 20)
        self.assertEqual(invoice.amount_tax, 4)
        closing = move.nondeductible_closing_move_id
        self.assertEqual(closing.state, "posted")
        vat_line = closing.line_ids.filtered(
            lambda ml: ml.account_id == self.vat_expense
        )
        self.assertEqual(vat_line.debit, 4)
        self.assertEqual(invoice.payment_state, "paid")
        # The self-invoice reversed: income and VAT collected back to zero,
        # then the VAT collected again as a non deductible expense.
        income = invoice.invoice_line_ids.account_id
        self.assertEqual(
            sum(
                (invoice.line_ids | closing.line_ids)
                .filtered(lambda ml: ml.account_id == income)
                .mapped("balance")
            ),
            0,
        )
        self.assertEqual(
            sum(
                (invoice.line_ids | closing.line_ids)
                .filtered(lambda ml: ml.account_id == collected)
                .mapped("balance")
            ),
            -4,
        )
        # The valuation entry is untouched, the VAT collected is an expense.
        self.assertEqual(self._valuation(move, self.loss_account).debit, 20)
        self.assertEqual(move.nondeductible_amount, 24)

        return closing

    def test_self_invoice(self):
        closing = self._check_self_invoice(storno=False)
        self.assertFalse(closing.line_ids.filtered("is_storno"))

    def test_self_invoice_storno(self):
        closing = self._check_self_invoice(storno=True)
        # The reversal of the self-invoice is negative on the same side.
        storno = closing.line_ids.filtered("is_storno")
        self.assertTrue(storno)
        self.assertTrue(all(line.debit <= 0 and line.credit <= 0 for line in storno))

    def test_picking(self):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.picking_type_out.id,
                "location_id": self.stock_location.id,
                "location_dest_id": self.inventory_location.id,
                "nondeductible_situation_id": self.situation.id,
                "move_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom_qty": 1,
                            "location_id": self.stock_location.id,
                            "location_dest_id": self.inventory_location.id,
                        }
                    )
                ],
            }
        )
        self.assertEqual(picking.move_ids.nondeductible_situation_id, self.situation)
