# Copyright 2024 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.stock_account.tests.test_anglo_saxon_valuation_reconciliation_common import (  # noqa: E501
    ValuationReconciliationTestCommon,
)


# these tests create accounting entries, and therefore need a chart of accounts
@tagged("post_install", "-at_install")
class TestStockAccountAngloSaxonCogsKit(ValuationReconciliationTestCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.anglo_saxon_accounting = True
        cls.env.user.group_ids |= (
            cls.env.ref("sales_team.group_sale_manager")
            | cls.env.ref("purchase.group_purchase_manager")
            | cls.env.ref("stock.group_stock_manager")
        )
        cls.account_valuation = cls.company_data["default_account_stock_valuation"]
        cls.account_expense = cls.company_data["default_account_expense"]
        cls.category = cls.stock_account_product_categ
        cls.category.property_account_expense_categ_id = cls.account_expense
        Product = cls.env["product.product"]
        cls.finished_product = Product.create(
            {
                "name": "KIT product",
                "type": "consu",
                "is_storable": False,
                "invoice_policy": "delivery",
                "categ_id": cls.category.id,
            }
        )
        cls.component1 = Product.create(
            {
                "name": "Component 1",
                "is_storable": True,
                "categ_id": cls.category.id,
                "standard_price": 20,
            }
        )
        cls.component2 = Product.create(
            {
                "name": "Component 2",
                "is_storable": True,
                "categ_id": cls.category.id,
                "standard_price": 10,
            }
        )
        cls.env["mrp.bom"].create(
            {
                "product_tmpl_id": cls.finished_product.product_tmpl_id.id,
                "product_qty": 1.0,
                "type": "phantom",
                "bom_line_ids": [
                    Command.create(
                        {"product_id": cls.component1.id, "product_qty": 2.0}
                    ),
                    Command.create(
                        {"product_id": cls.component2.id, "product_qty": 1.0}
                    ),
                ],
            }
        )

    def test_01_sale_mrp_anglo_saxon(self):
        """Test sale order for kit, deliver and invoice and ensure
        COGS is hit
        """
        stock = self.env.ref("stock.stock_location_stock")
        self.env["stock.quant"]._update_available_quantity(self.component1, stock, 6.0)
        self.env["stock.quant"]._update_available_quantity(self.component2, stock, 3.0)

        # Create a SO for three units of the finished product
        self.so = self.env["sale.order"].create(
            {
                "partner_id": self.partner_a.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.finished_product.id,
                            "product_uom_qty": 3,
                            "price_unit": 100,
                            "tax_ids": False,
                        }
                    )
                ],
            }
        )
        self.so.action_confirm()
        # Deliver the three finished products
        pick = self.so.picking_ids
        # To check the products on the picking
        self.assertEqual(pick.move_ids.product_id, self.component1 | self.component2)
        for move in pick.move_ids:
            move.quantity = move.product_uom_qty
        pick.move_ids.picked = True
        pick.button_validate()
        # Create the invoice
        self.invoice = self.so._create_invoices()
        # Changed the invoiced quantity of the finished product to 2
        move_form = Form(self.invoice)
        with move_form.invoice_line_ids.edit(0) as line_form:
            line_form.quantity = 2.0
        self.invoice = move_form.save()
        self.invoice.action_post()
        aml = self.invoice.line_ids
        aml_expense = aml.filtered(lambda line: line.account_id == self.account_expense)
        aml_valuation = aml.filtered(
            lambda line: line.account_id == self.account_valuation
        )
        # Check that the cost of Good Sold entries are equal to:
        # 2* (2 * 20 + 1 * 10) = 100
        self.assertEqual(
            sum(aml_expense.mapped("debit")),
            100,
            "Cost of Good Sold entry missing or mismatching",
        )
        self.assertEqual(
            sum(aml_valuation.mapped("credit")),
            100,
            "Stock valuation entry missing or mismatching",
        )
        # Now checking that the stock entries for the finished product are
        # created and not the component
        self.assertTrue(
            aml.filtered(
                lambda ml: (
                    ml.product_id == self.finished_product
                    and ml.account_id == self.account_expense
                )
            )
        )
        self.assertFalse(
            aml.filtered(
                lambda ml: (
                    ml.product_id == self.component1
                    and ml.account_id == self.account_expense
                )
            )
        )

    def test_02_purchase_mrp_anglo_saxon(self):
        """Test purchase order for kit, receive and invoice and ensure
        stock valuation account is hit
        """
        # Create a PO for three units of the finished product
        self.po = self.env["purchase.order"].create(
            {
                "partner_id": self.partner_a.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.finished_product.id,
                            "product_qty": 3,
                            "price_unit": 100,
                            "tax_ids": False,
                        }
                    )
                ],
            }
        )
        self.po.button_confirm()
        # Receive the three finished products
        pick = self.po.picking_ids
        # To check the products on the picking
        self.assertEqual(pick.move_ids.product_id, self.component1 | self.component2)
        for move in pick.move_ids:
            move.quantity = move.product_uom_qty
        pick.move_ids.picked = True
        pick.button_validate()
        # Create the invoice
        action = self.po.action_create_invoice()
        self.invoice = self.env["account.move"].browse(action["res_id"])
        self.invoice.invoice_date = self.invoice.date
        self.invoice.action_post()
        aml = self.invoice.line_ids
        aml_expense = aml.filtered(lambda line: line.account_id == self.account_expense)
        aml_valuation = aml.filtered(
            lambda line: line.account_id == self.account_valuation
        )
        # No line with expense account
        self.assertFalse(aml_expense)
        # Check that there is line with stock valuation account and amount:
        # 3*100 = 300
        self.assertEqual(
            sum(aml_valuation.mapped("debit")),
            300,
            "Stock valuation entry missing or mismatching",
        )
