This module allows you to choose the reversal method when reversing a
journal entry (a move that is not an invoice), as Odoo only offers to
post the reversal and reconcile it with the original entry:

- **Reverse**: the reversal is posted and reconciled with the journal
  entry (Odoo standard).
- **Reverse in Draft**: the reversal is created in draft and can be
  edited before being posted. It is not reconciled with the journal
  entry.
- **Reverse and Duplicate**: the reversal is posted and reconciled with
  the journal entry, and the original journal entry is duplicated as a
  new draft.
