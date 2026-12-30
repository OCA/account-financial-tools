This module adds an "Unreconciled" flag and discrepancy amount on Purchase Orders
to detect gaps between received stock move values (or received quantities for
non-stocked/dropship lines) and posted vendor bills in Odoo 19.

Because Odoo 19 removed stock interim accounts, this module integrates with
Odoo's native `account.accrued.orders.wizard` to create and reverse accrual
entries (using a configured current-liability accrual account and general
journal) without treating the stock valuation asset account as a clearing
account.
