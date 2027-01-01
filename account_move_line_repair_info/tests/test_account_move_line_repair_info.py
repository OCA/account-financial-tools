# Copyright 2022 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import Command
from odoo.tests import TransactionCase

from ..hooks import post_init_hook


class TestAccountMoveLineRepairInfo(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.warehouse = cls.env.ref("stock.warehouse0")
        cls.repair_type = cls.warehouse.repair_type_id
        cls.repair_type.default_remove_location_dest_id = cls.warehouse.lot_stock_id
        journal = cls.env["account.journal"].create(
            {"name": "Stock Journal", "code": "STJT", "type": "general"}
        )
        category = cls.env["product.category"].create(
            {
                "name": "Real time FIFO",
                "property_cost_method": "fifo",
                "property_valuation": "real_time",
                "property_stock_journal": journal.id,
                "property_stock_valuation_account_id": cls._create_account(
                    "valuation", "asset_current"
                ).id,
                "property_stock_account_input_categ_id": cls._create_account(
                    "input", "liability_current"
                ).id,
                "property_stock_account_output_categ_id": cls._create_account(
                    "output", "expense"
                ).id,
            }
        )
        cls.part = cls.env["product.product"].create(
            {
                "name": "Spare part",
                "is_storable": True,
                "categ_id": category.id,
                "standard_price": 10.0,
            }
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.part, cls.warehouse.lot_stock_id, 10.0
        )

    @classmethod
    def _create_account(cls, code, account_type):
        return cls.env["account.account"].create(
            {
                "name": f"Test {code}",
                "code": f"test.{code}",
                "account_type": account_type,
            }
        )

    def _do_repair(self, line_type):
        repair = self.env["repair.order"].create(
            {
                "picking_type_id": self.repair_type.id,
                "move_ids": [
                    Command.create(
                        {
                            "repair_line_type": line_type,
                            "product_id": self.part.id,
                            "product_uom_qty": 1.0,
                        }
                    )
                ],
            }
        )
        repair.action_validate()
        repair.action_repair_start()
        repair.move_ids.quantity = 1.0
        repair.move_ids.picked = True
        repair.action_repair_end()
        return repair

    def _get_journal_items(self, repair):
        layers = repair.move_ids.stock_valuation_layer_ids
        return layers.account_move_id.line_ids

    def _assert_repair_info(self, repair):
        journal_items = self._get_journal_items(repair)
        self.assertTrue(journal_items)
        self.assertEqual(journal_items.repair_order_id, repair)
        self.assertEqual(repair.account_move_line_ids, journal_items)

    def test_add_part(self):
        self._assert_repair_info(self._do_repair("add"))

    def test_remove_part(self):
        self._assert_repair_info(self._do_repair("remove"))

    def test_several_repairs(self):
        repair_1 = self._do_repair("add")
        repair_2 = self._do_repair("add")
        self._assert_repair_info(repair_1)
        self._assert_repair_info(repair_2)

    def test_post_init_hook(self):
        repair = self._do_repair("add")
        journal_items = self._get_journal_items(repair)
        journal_items.repair_order_id = False
        self.env.flush_all()
        post_init_hook(self.env)
        self.env.invalidate_all()
        self._assert_repair_info(repair)
