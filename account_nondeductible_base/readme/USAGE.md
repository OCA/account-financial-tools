## Configuration

1. Create the non deductible taxes. The tax lines of their distribution that
   are not in the tax closing give the non deductible VAT and the account it
   is booked on, e.g. a tax leaving 50% of its VAT non deductible on the non
   deductible VAT expense account.
2. Create a fiscal position for the situation:
   - tax mapping: each regular purchase tax to its non deductible tax (or, for
     a self-invoice, to the sale tax collecting the VAT);
   - account mapping: each expense account to its non deductible account. Only
     expense accounts can be mapped.
3. Go to *Invoicing / Accounting > Configuration > Non Deductible Situations*
   and create the situation: the fiscal position, the adjustment journal, the
   non deductible percent of the expense, the monthly cap if any, and either
   *Adjust VAT* or *Issue A Self-Invoice*.

Choose the situation on the document: a vendor bill line, a transfer or a stock
move, a counted quantity, an asset profile or an asset. A warning is shown when
the fiscal position does not map its taxes or its expense account.

The document itself is never changed. The non deductible part is booked
separately, as below, when the document is posted, and cancelled (or reversed
in a closed period) when it is reset or cancelled.

## Adjustment entry

Situation *Car with mixed use*: *Adjust VAT*, non deductible expense 50%,
fiscal position mapping the 21% VAT to a 21% VAT 50% non deductible, and the
fuel expense account to the non deductible fuel expense account.

A bill of 1,000 + 210 VAT is booked as usual. Its adjustment entry swaps the
regular tax for the non deductible tax on the same base, and moves half of the
expense to the non deductible account:

| Account                   | Debit | Credit | Tax                               |
| ------------------------- | ----- | ------ | --------------------------------- |
| Fuel expense              |       | 1,000  | 21% VAT (base)                    |
| Fuel expense              | 500   |        | 21% VAT 50% non deductible (base) |
| Non deductible fuel exp.  | 500   |        | 21% VAT 50% non deductible (base) |
| Deductible VAT            |       | 210    | 21% VAT                           |
| Deductible VAT            | 105   |        | 21% VAT 50% non deductible        |
| Non deductible VAT exp.   | 105   |        | 21% VAT 50% non deductible        |

The tax lines and their tax grids come from the taxes: the purchase is
reported with its non deductible tax. In the end 105 of VAT stays deducted,
105 is an expense, and 500 of the expense is non deductible. The non
deductible amount for the profit tax is 500 + 50% of 105 = 552.50.

With a 100% non deductible tax the whole 210 goes to the expense. Without
*Adjust VAT* only the expense is moved. With storno accounting the lines
reversing amounts of the document are negative amounts on the same side.

## Self-invoice

Situation *Goods given free of charge above the threshold*: *Issue A
Self-Invoice*, a sale journal and an income account (e.g. other operating
income), fiscal position mapping the 21% purchase VAT to the 21% collected
VAT, and the expense account of the goods to the non deductible VAT expense
account.

Goods worth 1,000 given away are booked out of the stock as usual. The VAT is
collected through a self-invoice issued to the company:

| Account          | Debit | Credit |
| ---------------- | ----- | ------ |
| Receivable       | 1,210 |        |
| Other income     |       | 1,000  |
| VAT collected    |       | 210    |

Its closing entry reverses it, then books the VAT collected as a non
deductible expense; the receivable is reconciled:

| Account                 | Debit | Credit |
| ----------------------- | ----- | ------ |
| Other income            | 1,000 |        |
| VAT collected           | 210   |        |
| Receivable              |       | 1,210  |
| Non deductible VAT exp. | 210   |        |
| VAT collected           |       | 210    |

In the end the VAT collected (210) is a non deductible expense, the income
and the receivable are back to zero, and the VAT is reported once, from the
self-invoice. With storno accounting the reversal is booked as negative
amounts on the same side.

## Profit tax return

`account.nondeductible.situation.get_nondeductible_expenses(company,
date_from, date_to)` sums the non deductible expenses of the period by
situation, from every document with a situation (bills, stock moves,
depreciation lines).
