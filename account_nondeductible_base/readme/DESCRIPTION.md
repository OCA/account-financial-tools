This module adds non deductible situations: the reasons why a purchase, a
stock exit or a fixed asset is fully or partly non deductible, e.g. a car
used both for the business and privately.

A situation gives:

- whether the VAT is adjusted;
- the non deductible percent of the expense for the profit tax;
- a monthly cap of the deductible amount, e.g. for the depreciation of a
  passenger car;
- a fiscal position: its tax mapping gives the non deductible taxes, its
  account mapping the non deductible expense accounts;
- the journal of the adjustment entries.

The documents are never changed. The non deductible part is booked in a
separate adjustment entry, linked to the document. With storno accounting,
its lines reversing amounts of the document are negative amounts on the same
side:

- the regular tax is reversed and the non deductible tax booked instead, on
  the same base. The non deductible tax gives how much of the VAT is not
  deducted, its accounts and its tax grids, e.g. a tax leaving 50% of its VAT
  non deductible for a car with mixed use;
- the non deductible share of the expense is moved to its non deductible
  account.

When the document is reset or its situation removed, the adjustment entry is
cancelled, or reversed when its period is closed.

It is a base module: the documents where the situation can be chosen come with
the other modules of the family (vendor bills, stock, fixed assets). It also
sums the non deductible expenses of a period by situation, for the profit tax
return.
