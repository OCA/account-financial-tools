# Copyright (c) 2014 ACSONE SA/NV (acsone.eu).
# Copyright 2009-2018 Noviat
# Copyright 2021 Tecnativa - João Marques
# Copyright 2026 Akretion (https://www.akretion.com).
# Copyright 2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from io import BytesIO

from openpyxl import load_workbook

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, freeze_time, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@freeze_time("2025-12-31")
@tagged("post_install", "-at_install")
class TestAssetManagement(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account_expense = cls.company_data["default_account_expense"]
        cls.account_revenue = cls.company_data["default_account_revenue"]
        cls.account_asset = cls.company_data["default_account_assets"]
        cls.account_depreciation = cls.account_asset.copy()
        plan = cls.env["account.analytic.plan"].create({"name": "Default"})
        cls.analytic_account = cls.env["account.analytic.account"].create(
            {"name": "Test analytic account", "plan_id": plan.id}
        )
        cls.group = cls.env["account.asset.group"].create(
            {"name": "Fixed Assets", "code": "FA"}
        )
        cls.subgroup = cls.env["account.asset.group"].create(
            {"name": "Tangible Fixed Assets", "parent_id": cls.group.id}
        )
        cls.profile = cls.env["account.asset.profile"].create(
            {
                "name": "Cars - 5 Years",
                "account_expense_depreciation_id": cls.account_expense.id,
                "account_asset_id": cls.account_asset.id,
                "account_depreciation_id": cls.account_depreciation.id,
                "account_plus_value_id": cls.account_revenue.id,
                "account_min_value_id": cls.account_expense.id,
                "journal_id": cls.company_data["default_journal_misc"].id,
                "group_ids": [Command.set(cls.subgroup.ids)],
                "method_time": "year",
                "method_number": 5,
                "method_period": "year",
                "analytic_distribution": {cls.analytic_account.id: 100},
            }
        )
        # Used by the tests of the modules that inherit this class
        cls.asset_model = cls.env["account.asset"]
        cls.asset_profile_model = cls.env["account.asset.profile"]
        cls.partner = cls.partner_a
        cls.car5y = cls.profile
        cls.ict3Y = cls.profile.copy({"name": "Hardware - 3 Years", "method_number": 3})

    @classmethod
    def _create_asset(cls, **vals):
        return cls.env["account.asset"].create(
            {
                "name": "Test asset",
                "profile_id": cls.profile.id,
                "purchase_value": 1000,
                "date_start": "2025-01-01",
                **vals,
            }
        )

    def _get_depreciation_lines(self, asset):
        return asset.depreciation_line_ids.filtered(lambda x: x.type == "depreciate")

    def test_depreciation_board(self):
        """Amounts of the depreciation lines, by their position in the board"""
        prorata = {
            "purchase_value": 3333,
            "method_period": "month",
            "prorata": True,
        }
        month = {"purchase_value": 10000, "method_period": "month"}
        progress = {"date_start": "2025-07-07", "method_progress_factor": 0.40}
        # (name, asset values, initial balance entry, number of lines, amounts)
        cases = [
            (
                "linear",
                {"purchase_value": 12000, "salvage_value": 2000},
                None,
                5,
                dict.fromkeys(range(5), 2000),
            ),
            (
                "linear until a date",
                {"method_number": 0, "method_end": "2026-12-31"},
                None,
                2,
                {0: 500, 1: 500},
            ),
            (
                "number of depreciations",
                {"method_time": "number", "method_number": 10, **month},
                None,
                10,
                dict.fromkeys(range(10), 1000),
            ),
            (
                "prorata",
                {"date_start": "2025-07-07", **prorata},
                None,
                61,
                {0: 47.33, 1: 55.55, 5: 55.55, -1: 8.22},
            ),
            (
                "prorata in a leap year",
                {"date_start": "2024-07-07", **prorata},
                None,
                61,
                {0: 46.44, 1: 55.55, 5: 55.55, -1: 9.11},
            ),
            (
                "prorata with the previous year as initial balance",
                {"date_start": "2025-07-07", **prorata},
                ("2025-12-31", 325.08),
                56,
                {1: 55.55, 2: 55.55, -1: 8.22},
            ),
            (
                # 325.08 is too high for a leap year: the next line is corrected
                "prorata with a leap year as initial balance",
                {"date_start": "2024-07-07", **prorata},
                ("2024-12-31", 325.08),
                56,
                {1: 54.66, 2: 55.55, -1: 9.11},
            ),
            (
                "prorata with part of the year as initial balance",
                {"date_start": "2025-07-07", **prorata},
                ("2025-11-30", 279.44),
                57,
                {1: 45.64, 2: 55.55, -1: 8.22},
            ),
            (
                "prorata by days",
                {
                    "date_start": "2019-07-07",
                    "days_calc": True,
                    "use_leap_years": False,
                    **prorata,
                },
                None,
                61,
                # 3333 / 1827 days by 25, 31, 31 and 30 days
                {0: 45.61, 1: 56.55, 2: 54.73, 3: 56.55, -1: 11.05},
            ),
            (
                # 10000 / 1826 days * 365 days = 1998.90 in the first year
                "monthly with leap years",
                {"date_start": "2019-01-01", "use_leap_years": True, **month},
                None,
                60,
                {**dict.fromkeys(range(11), 166.58), 11: 166.52},
            ),
            (
                # The deviation of the year is compensated in its last month
                "monthly without leap years",
                {"date_start": "2019-01-01", **month},
                None,
                60,
                {**dict.fromkeys(range(11), 166.67), 11: 166.63},
            ),
            (
                "degressive",
                {"method": "degressive", **progress},
                None,
                5,
                {0: 400, 1: 240, 2: 144, 3: 86.40, 4: 129.60},
            ),
            (
                "degressive-linear",
                {"method": "degr-linear", **progress},
                None,
                4,
                {0: 400, 1: 240, 2: 200, 3: 160},
            ),
            (
                # The quarters before the start are grouped in the first line
                "degressive-linear by quarter",
                {"method": "degr-linear", "method_period": "quarter", **progress},
                None,
                14,
                {0: 300, 2: 60, 6: 50, 12: 40},
            ),
            (
                "degressive up to the salvage value",
                {"method": "degr-limit", "salvage_value": 100, **progress},
                None,
                5,
                {0: 400, 1: 240, 2: 144, 3: 86.40, 4: 29.60},
            ),
            (
                "linear up to the salvage value",
                {"method": "linear-limit", "salvage_value": 100},
                None,
                5,
                {0: 200, 1: 200, 2: 200, 3: 200, 4: 100},
            ),
        ]
        for name, vals, init_entry, count, amounts in cases:
            with self.subTest(name):
                asset = self._create_asset(**vals)
                if init_entry:
                    self.env["account.asset.line"].create(
                        {
                            "asset_id": asset.id,
                            "line_date": init_entry[0],
                            "amount": init_entry[1],
                            "init_entry": True,
                        }
                    )
                asset.compute_depreciation_board()
                lines = self._get_depreciation_lines(asset)
                self.assertEqual(len(lines), count)
                for index, amount in amounts.items():
                    self.assertAlmostEqual(lines[index].amount, amount, places=2)
                self.assertAlmostEqual(
                    sum(lines.mapped("amount")),
                    asset.purchase_value - asset.salvage_value,
                    places=2,
                )
                self.assertAlmostEqual(
                    asset.value_depreciated, init_entry[1] if init_entry else 0
                )

    def test_missed_depreciations(self):
        """Lines of a closed period are initial balance, or carried forward"""
        self.company_data["company"].fiscalyear_lock_date = "2025-05-31"
        vals = {"purchase_value": 5000, "method_number": 1, "method_period": "month"}
        for carry_forward, missed, first in (
            (False, 416.67, 416.67),
            (True, 0, 2500.02),
        ):
            with self.subTest(carry_forward=carry_forward):
                asset = self._create_asset(
                    carry_forward_missed_depreciations=carry_forward, **vals
                )
                asset.compute_depreciation_board()
                lines = self._get_depreciation_lines(asset)
                self.assertEqual(lines.mapped("init_entry"), [True] * 5 + [False] * 7)
                for line, amount in zip(
                    lines,
                    [missed] * 5 + [first] + [416.67] * 5 + [416.63],
                    strict=True,
                ):
                    self.assertAlmostEqual(line.amount, amount, places=2)

    @mute_logger("odoo.models.unlink")
    def test_depreciation_entries(self):
        """Post, delete and post again the entries until the asset is closed"""
        asset = self._create_asset(
            method_time="number", method_number=10, method_period="month"
        )
        asset.compute_depreciation_board()
        asset.validate()
        lines = self._get_depreciation_lines(asset)
        lines[0].create_move()
        move = lines[0].move_id
        self.assertRecordValues(
            move.line_ids.sorted("debit"),
            [
                {
                    "account_id": self.account_depreciation.id,
                    "debit": 0,
                    "credit": 100,
                    "analytic_distribution": False,
                },
                {
                    "account_id": self.account_expense.id,
                    "debit": 100,
                    "credit": 0,
                    "analytic_distribution": {str(self.analytic_account.id): 100},
                },
            ],
        )
        self.assertEqual(asset.value_depreciated, 100)
        self.assertEqual(asset.value_residual, 900)
        with self.assertRaisesRegex(UserError, "should remove such entries from the"):
            move.unlink()
        lines[0].unlink_move()
        self.assertFalse(move.exists())
        self.assertEqual(asset.value_depreciated, 0)
        self.assertEqual(asset.value_residual, 1000)
        # The amount left after posting all the lines goes to a new one
        lines[-1].amount -= 0.10
        lines.create_move()
        self.assertEqual(asset.value_residual, 0.10)
        self.assertEqual(asset.state, "open")
        asset.compute_depreciation_board()
        new_line = self._get_depreciation_lines(asset) - lines
        self.assertEqual(new_line.amount, 0.10)
        new_line.create_move()
        self.assertEqual(asset.value_residual, 0)
        self.assertEqual(asset.state, "close")

    def test_reverse_entry(self):
        """The entries of a profile with reversal are reversed, not deleted"""
        self.profile.allow_reversal = True
        asset = self._create_asset()
        asset.compute_depreciation_board()
        asset.validate()
        line = self._get_depreciation_lines(asset)[0]
        # A reversal with a future date is posted by Odoo on that date
        for date_reversal, state in (("2025-12-31", "posted"), ("2026-01-15", "draft")):
            line.create_move()
            move = line.move_id
            action = line.unlink_move()
            wizard = self.env[action["res_model"]].with_context(**action["context"])
            wizard.create({"date_reversal": date_reversal}).reverse_move()
            self.assertEqual(move.reversal_move_ids.state, state)
            self.assertFalse(line.move_id)
            self.assertEqual(asset.value_residual, 1000)

    def test_scheduled_entries(self):
        """The scheduled action posts the lines up to today of the open assets"""
        assets = self._create_asset(method_period="quarter") + self._create_asset(
            date_start="2024-01-01"
        )
        draft_asset = self._create_asset()
        (assets + draft_asset).compute_depreciation_board()
        assets.validate()
        self.env.ref(
            "account_asset_management.ir_cron_assets_generator"
        ).method_direct_trigger()
        for asset, count in ((assets[0], 4), (assets[1], 2), (draft_asset, 0)):
            lines = self._get_depreciation_lines(asset)
            self.assertEqual(
                lines.mapped("move_check"),
                [True] * count + [False] * (len(lines) - count),
            )

    @mute_logger("odoo.models.unlink")
    def test_early_removal(self):
        asset = self._create_asset(
            purchase_value=5000, date_start="2019-01-01", method_period="quarter"
        )
        asset.compute_depreciation_board()
        asset.validate()
        action = asset.remove()
        wizard = (
            self.env["account.asset.remove"]
            .with_context(**action["context"])
            .create({"date_remove": "2019-01-31"})
        )
        wizard.remove()
        self.assertEqual(asset.state, "removed")
        depreciation_line, remove_line = asset.depreciation_line_ids[1:]
        self.assertAlmostEqual(depreciation_line.amount, 81.46, places=2)
        self.assertTrue(depreciation_line.move_id)
        self.assertRecordValues(
            remove_line.move_id.line_ids.sorted("balance"),
            [
                {"account_id": self.account_asset.id, "balance": -5000},
                {"account_id": self.account_depreciation.id, "balance": 81.46},
                {"account_id": self.account_expense.id, "balance": 4918.54},
            ],
        )

    def test_sale_removal(self):
        """The gain of a depreciated asset is the amount of its sale invoice"""
        asset = self._create_asset(
            date_start="2019-01-01",
            method_time="number",
            method_number=10,
            method_period="month",
        )
        asset.compute_depreciation_board()
        asset.validate()
        self._get_depreciation_lines(asset).create_move()
        sale_invoice = self.init_invoice("out_invoice", amounts=[500])
        with Form(sale_invoice) as invoice_form:
            with invoice_form.invoice_line_ids.edit(0) as line_form:
                line_form.asset_id = asset
        self.assertEqual(sale_invoice.invoice_line_ids.account_id, self.account_asset)
        action = asset.remove()
        wizard = (
            self.env["account.asset.remove"]
            .with_context(**action["context"])
            .create({"date_remove": "2019-01-31"})
        )
        self.assertEqual(wizard.sale_value, 500)
        with self.assertRaisesRegex(
            UserError, "The removal date must be after the last depreciation date"
        ):
            wizard.remove()
        wizard.date_remove = "2020-01-31"
        wizard.remove()
        remove_line = asset.depreciation_line_ids.filtered(lambda x: x.type == "remove")
        self.assertEqual(remove_line.amount, 0)
        self.assertRecordValues(
            remove_line.move_id.line_ids.sorted("balance"),
            [
                {"account_id": self.account_asset.id, "balance": -1000},
                {"account_id": self.account_revenue.id, "balance": -500},
                {"account_id": self.account_asset.id, "balance": 500},
                {"account_id": self.account_depreciation.id, "balance": 1000},
            ],
        )

    def test_assets_from_invoice(self):
        invoice = self.init_invoice("in_invoice", amounts=[2000, 10000])
        invoice.invoice_line_ids[0].write(
            {"quantity": 2, "asset_profile_id": self.profile.id}
        )
        invoice.action_post()
        asset = invoice.line_ids.asset_id
        self.assertRecordValues(
            asset, [{"purchase_value": 4000, "state": "draft", "code": invoice.name}]
        )
        # The assets are created again when the invoice is posted again: now one
        # by unit, with its board computed and already confirmed
        invoice.button_draft()
        self.assertFalse(asset.exists())
        self.profile.write({"asset_product_item": True, "open_asset": True})
        invoice.invoice_line_ids[0].quantity = 2
        invoice.action_post()
        assets = invoice.line_ids.asset_id
        self.assertRecordValues(assets, [{"purchase_value": 2000, "state": "open"}] * 2)
        for asset in assets:
            self.assertEqual(len(self._get_depreciation_lines(asset)), 5)

    def test_salvage_value_from_profile(self):
        for salvage_type, salvage_value in (("percent", 50), ("fixed", 5)):
            self.profile.write({"salvage_type": salvage_type, "salvage_value": 5})
            self.assertEqual(self._create_asset().salvage_value, salvage_value)

    def test_xlsx_report(self):
        """Assets of the group and its subgroups, in the sheets of their dates"""
        assets = self._create_asset(name="Old asset", date_start="2023-01-01")
        assets += self._create_asset(name="New asset")
        assets.validate()
        assets += self._create_asset(name="Draft asset")
        self.assertEqual(assets.group_ids, self.subgroup)
        wizard = self.env["wiz.account.asset.report"].create(
            {
                "asset_group_id": self.group.id,
                "date_from": "2025-01-01",
                "date_to": "2025-12-31",
            }
        )
        action = wizard.xls_export()
        content, _type = (
            self.env[f"report.{action['report_name']}"]
            .with_context(active_model=wizard._name, **action["context"])
            .create_xlsx_report(wizard.ids, data=action["data"])
        )
        acquisitions, active, removals = (
            {cell for row in sheet.iter_rows(values_only=True) for cell in row}
            for sheet in load_workbook(BytesIO(content)).worksheets
        )
        names = {"Old asset", "New asset", "Draft asset"}
        self.assertEqual(acquisitions & names, {"New asset"})
        self.assertEqual(active & names, {"Old asset", "New asset"})
        self.assertFalse(removals & names)

    @mute_logger("odoo.models.unlink")
    def test_load_other_chart_template(self):
        """The assets of a demo company don't block loading another chart template"""
        asset = self._create_asset()
        asset.compute_depreciation_board()
        asset.validate()
        self._get_depreciation_lines(asset)[0].create_move()
        self.env.ref("base.module_account").demo = True
        company = self.company_data["company"]
        company.chart_template = False
        self.env["account.chart.template"].try_loading(
            "generic_coa", company, install_demo=False
        )
        self.assertFalse(asset.exists())
        self.assertFalse(self.profile.exists())

    def _create_non_depreciable_profile(self):
        manager = new_test_user(
            self.env, login="asset_manager", groups="account.group_account_manager"
        )
        with Form(self.env["account.asset.profile"].with_user(manager)) as profile_form:
            profile_form.name = "Land"
            profile_form.method = "none"
            profile_form.account_asset_id = self.account_asset
            profile_form.journal_id = self.company_data["default_journal_misc"]
        return profile_form.record

    def _create_accountant(self):
        return new_test_user(
            self.env, login="asset_accountant", groups="account.group_account_user"
        )

    def test_non_depreciable_asset(self):
        """The profile form fills the accounts, the board has no depreciation"""
        profile = self._create_non_depreciable_profile()
        self.assertEqual(profile.account_depreciation_id, self.account_asset)
        self.assertEqual(profile.account_expense_depreciation_id, self.account_asset)
        accountant = self._create_accountant()
        with self.assertRaises(AccessError):
            profile.with_user(accountant).write({"method": "linear"})
        asset = self._create_asset(profile_id=profile.id).with_user(accountant)
        self.assertRecordValues(asset, [{"method": "none", "method_number": 5}])
        asset.compute_depreciation_board()
        asset.validate()
        self.assertEqual(asset.depreciation_line_ids.mapped("type"), ["create"])
        self.assertEqual(asset.value_residual, 1000)
        self.assertEqual(asset.state, "open")

    def test_non_depreciable_removal(self):
        """The removal posts the full value of the asset, scrapped or sold"""
        profile = self._create_non_depreciable_profile()
        accountant = self._create_accountant()
        account_sale = self.company_data["default_account_receivable"]
        for posting_regime, vals, counterparts in (
            (
                "residual_value",
                {"account_residual_value_id": self.account_expense.id},
                [{"account_id": self.account_expense.id, "balance": 1000}],
            ),
            (
                "gain_loss_on_sale",
                {
                    "sale_value": 1200,
                    "account_sale_id": account_sale.id,
                    "account_plus_value_id": self.account_revenue.id,
                    "account_min_value_id": self.account_expense.id,
                },
                [
                    {"account_id": self.account_revenue.id, "balance": -200},
                    {"account_id": account_sale.id, "balance": 1200},
                ],
            ),
        ):
            with self.subTest(posting_regime):
                asset = self._create_asset(profile_id=profile.id).with_user(accountant)
                asset.compute_depreciation_board()
                asset.validate()
                action = asset.remove()
                wizard = (
                    asset.env["account.asset.remove"]
                    .with_context(**action["context"])
                    .create(
                        {
                            "date_remove": "2025-06-30",
                            "posting_regime": posting_regime,
                            **vals,
                        }
                    )
                )
                wizard.remove()
                self.assertEqual(asset.state, "removed")
                remove_line = asset.depreciation_line_ids.filtered(
                    lambda x: x.type == "remove"
                )
                self.assertRecordValues(
                    remove_line.move_id.line_ids.sorted("balance"),
                    [
                        {"account_id": self.account_asset.id, "balance": -1000},
                        *counterparts,
                    ],
                )

    def test_non_depreciable_removal_refused_to_billing_user(self):
        profile = self._create_non_depreciable_profile()
        asset = self._create_asset(profile_id=profile.id)
        asset.compute_depreciation_board()
        asset.validate()
        billing_user = new_test_user(
            self.env, login="asset_billing", groups="account.group_account_invoice"
        )
        action = asset.with_user(billing_user).remove()
        with self.assertRaises(AccessError):
            self.env["account.asset.remove"].with_user(billing_user).with_context(
                **action["context"]
            ).create({"date_remove": "2025-06-30"})
        self.assertEqual(asset.state, "open")
