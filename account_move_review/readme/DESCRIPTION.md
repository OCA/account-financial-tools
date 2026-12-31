This module extends Odoo's core ``account.move.checked`` workflow with a dedicated
reviewer role, server-enforced review protection, and a reset-to-draft notes wizard:

- Dedicated *Entry Reviewer* security group outside the Accounting category
  (implies Accounting Manager without being granted to regular accountants).
- Restricts core ``Set as Checked`` (``button_set_checked``) and protected review
  fields (``checked``, ``review_returned``, ``reviewed_by_id``, ``reviewed_date``,
  ``review_notes``) server-side in ``create``/``write`` so non-reviewers cannot
  bypass review state over RPC.
- Optional per-company setting (*Restrict Reset to Draft to Reviewers*) to block
  non-reviewers from resetting posted entries and payments to draft and keep
  entries posted by non-reviewers unchecked until reviewed.
- Reset-to-draft wizard with optional notes and direct chatter notification to the
  entry creator.
- Filters and grouping across moves, invoices, journal items, and payments.
