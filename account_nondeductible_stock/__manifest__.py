# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).
{
    "name": "Account Non Deductible Stock",
    "version": "19.0.1.0.0",
    "category": "Accounting/Accounting",
    "license": "LGPL-3",
    "summary": "Non deductible situation on the stock exits: inventory losses, "
    "consumption for non deductible purposes",
    "author": "NextERP Romania, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/account-financial-tools",
    "depends": ["stock_account", "account_nondeductible_base"],
    "data": [
        "views/stock_picking_views.xml",
        "views/stock_quant_views.xml",
    ],
    "installable": True,
    "development_status": "Mature",
    "maintainers": ["feketemihai"],
}
