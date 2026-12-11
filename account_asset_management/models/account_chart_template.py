# Copyright 2026 Akretion (https://www.akretion.com).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models

from odoo.addons.base.models.ir_model import MODULE_UNINSTALL_FLAG


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    def _load(self, template_code, company, install_demo, force_create=True):
        if (
            template_code != company.chart_template
            and not company.parent_id
            and (
                not company.root_id._existing_accounting()
                or self.env.ref("base.module_account").demo
            )
        ):
            self._unlink_asset_data(company)
        return super()._load(
            template_code, company, install_demo, force_create=force_create
        )

    def _unlink_asset_data(self, company):
        for model in ("account.asset", "account.move", "account.asset.profile"):
            self.env[model].sudo().with_context(active_test=False).search(
                [("company_id", "child_of", company.id)]
            ).with_context(**{MODULE_UNINSTALL_FLAG: True}).unlink()
