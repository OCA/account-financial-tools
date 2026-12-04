# Copyright 2026 Akretion (https://www.akretion.com).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestChartTemplateReload(AccountTestInvoicingCommon):
    def test_load_other_chart_template_on_demo_company_with_assets(self):
        company = self.company_data["company"]
        profile = self.env["account.asset.profile"].create(
            {
                "name": "Hardware - 3 Years",
                "account_expense_depreciation_id": self.company_data[
                    "default_account_expense"
                ].id,
                "account_asset_id": self.company_data["default_account_assets"].id,
                "account_depreciation_id": self.company_data[
                    "default_account_assets"
                ].id,
                "journal_id": self.company_data["default_journal_purchase"].id,
                "method_time": "year",
                "method_number": 3,
                "method_period": "year",
            }
        )
        asset = self.env["account.asset"].create(
            {
                "name": "Laptop",
                "profile_id": profile.id,
                "purchase_value": 3000.0,
                "date_start": "2025-01-01",
            }
        )
        asset.compute_depreciation_board()
        asset.validate()
        asset.depreciation_line_ids[1].create_move()
        self.env.ref("base.module_account").demo = True
        company.chart_template = False

        self.env["account.chart.template"].try_loading(
            "generic_coa", company, install_demo=False
        )

        self.assertFalse(asset.exists())
        self.assertFalse(profile.exists())
