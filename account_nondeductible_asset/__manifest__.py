# Copyright 2026 NextERP Romania SRL
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
{
    "name": "Account Non Deductible Asset",
    "version": "19.0.1.0.0",
    "category": "Accounting/Accounting",
    "license": "AGPL-3",
    "summary": "Non deductible situation on the fixed assets: deductible "
    "monthly cap and non deductible share of the depreciation",
    "author": "NextERP Romania, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/account-financial-tools",
    "depends": ["account_asset_management", "account_nondeductible_base"],
    "data": ["views/account_asset_views.xml"],
    "installable": True,
    "development_status": "Mature",
    "maintainers": ["feketemihai"],
}
