In Accounting Settings under **Purchase Accruals**, configure:

- **Auto-accrue on PO Lock**
- **Accrual Account On Purchases** (Current Liabilities account)
- **Accrual Journal for Purchases** (Miscellaneous journal)
- **Purchase Reconcile Tolerance (%)**

Accountants can filter Purchase Orders with the **Unreconciled** search filter
to find confirmed POs with unaccrued receipt-vs-bill discrepancies, view the
related posted vendor bill lines, inspect created **Accrual Entries**, or click
**Reconcile** to generate an accrual and automatic next-day reversal entry via
`account.accrued.orders.wizard`.

When locking a PO with auto-accrue enabled, an accrual entry is created (or the
tolerance warning wizard is shown if the discrepancy exceeds the configured
percentage of the PO total in company currency). If quantity matches but stock
valuation was manually adjusted, locking opens the accrual wizard for review.
