# Copyright 2026 NextERP Romania SRL
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import date

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestAsset(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        account_obj = cls.env["account.account"]
        cls.asset_account = account_obj.create(
            {"code": "213300", "name": "Cars", "account_type": "asset_fixed"}
        )
        cls.depr_account = account_obj.create(
            {
                "code": "281300",
                "name": "Depreciation",
                "account_type": "asset_fixed",
            }
        )
        cls.expense = account_obj.create(
            {
                "code": "681100",
                "name": "Depreciation expense",
                "account_type": "expense_depreciation",
            }
        )
        cls.nd_expense = cls.expense.copy({"code": "681190"})
        journal = cls.env["account.journal"].create(
            {"name": "Depreciation", "code": "DEPR", "type": "general"}
        )
        cls.position = cls.env["account.fiscal.position"].create(
            {
                "name": "Non deductible",
                "account_ids": [
                    (
                        0,
                        0,
                        {
                            "account_src_id": cls.expense.id,
                            "account_dest_id": cls.nd_expense.id,
                        },
                    )
                ],
            }
        )
        cls.situation = cls.env["account.nondeductible.situation"].create(
            {
                "name": "Car with mixed use",
                "expense_nondeductible_percent": 50,
                "monthly_cap": 1500,
                "journal_id": journal.id,
            }
        )
        cls.profile = cls.env["account.asset.profile"].create(
            {
                "name": "Cars",
                "company_id": company.id,
                "journal_id": journal.id,
                "account_asset_id": cls.asset_account.id,
                "account_depreciation_id": cls.depr_account.id,
                "account_expense_depreciation_id": cls.expense.id,
                "method": "linear",
                "method_time": "number",
                "method_period": "month",
                "method_number": 60,
                "nondeductible_situation_id": cls.situation.id,
            }
        )

    def _car(self):
        asset = self.env["account.asset"].create(
            {
                "name": "Car",
                "profile_id": self.profile.id,
                "purchase_value": 240000,
                "date_start": date(2026, 1, 1),
            }
        )
        asset.compute_depreciation_board()
        asset.validate()
        return asset

    def _first_line(self, asset):
        return asset.depreciation_line_ids.filtered(
            lambda line: line.type == "depreciate"
        ).sorted("line_date")[:1]

    def test_cap_and_percent(self):
        asset = self._car()
        self.assertEqual(asset.nondeductible_situation_id, self.situation)
        line = self._first_line(asset)
        # 4000 a month: 2500 above the cap, half of the 1500 non deductible.
        self.assertEqual(line.amount, 4000)
        self.assertEqual(line.nondeductible_amount, 3250)

    def test_posted_line_frozen(self):
        asset = self._car()
        line = self._first_line(asset)
        line.create_move()
        self.situation.monthly_cap = 0
        self.assertEqual(line.nondeductible_amount, 3250)
        next_line = asset.depreciation_line_ids.filtered(
            lambda dl: dl.type == "depreciate" and not dl.move_id
        ).sorted("line_date")[:1]
        self.assertEqual(next_line.nondeductible_amount, 2000)
        situation_obj = self.env["account.nondeductible.situation"]
        expenses = situation_obj.get_nondeductible_expenses(
            self.env.company, date(2026, 1, 1), date(2026, 12, 31)
        )
        self.assertEqual(expenses[self.situation], 3250)

    def test_adjustment_entry(self):
        self.situation.fiscal_position_id = self.position
        asset = self._car()
        self.assertFalse(asset.nondeductible_warning)
        line = self._first_line(asset)
        line.create_move()
        # The depreciation entry is untouched.
        self.assertEqual(
            line.move_id.line_ids.filtered(
                lambda ml: ml.account_id == self.expense
            ).debit,
            4000,
        )
        adjustment = line.nondeductible_move_id
        nd_line = adjustment.line_ids.filtered(
            lambda ml: ml.account_id == self.nd_expense
        )
        self.assertEqual(nd_line.debit, 3250)
        self.assertEqual(asset.nondeductible_move_count, 1)
        action = asset.action_view_nondeductible_lines()
        self.assertEqual(action["context"]["group_by"], ["date:month"])
        lines = self.env["account.move.line"].search(action["domain"])
        self.assertEqual(lines.move_id, adjustment)
        line.unlink_move()
        self.assertFalse(line.nondeductible_move_id)

    def test_no_mapping_no_entry(self):
        asset = self._car()
        line = self._first_line(asset)
        line.create_move()
        self.assertFalse(line.nondeductible_move_id)

    def test_warning(self):
        other = self.expense.copy({"code": "681191"})
        self.position.account_ids.account_src_id = other
        self.situation.fiscal_position_id = self.position
        asset = self._car()
        self.assertIn(self.expense.display_name, asset.nondeductible_warning)
