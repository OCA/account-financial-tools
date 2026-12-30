# Copyright 2019-21 ForgeFlow S.L.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    purchase_reconcile_account_id = fields.Many2one(
        "account.account",
        domain=[("active", "=", True), ("account_type", "=", "liability_current")],
        check_company=True,
        string="Accrual Account On Purchases",
        ondelete="restrict",
        copy=False,
        help="Accrual account (Current Liabilities) used when creating accrued "
        "expense entries for Purchase Orders with receipt-vs-bill discrepancies.",
    )
    purchase_reconcile_journal_id = fields.Many2one(
        "account.journal",
        domain=[("type", "=", "general")],
        check_company=True,
        string="Accrual Journal for Purchases",
        help="Miscellaneous journal used for Purchase Order accrual entries.",
    )
    purchase_lock_auto_reconcile = fields.Boolean(
        string="Auto-accrue on PO Lock",
        help="Automatically create an accrual entry when locking a Purchase Order "
        "with unreconciled receipt-vs-bill discrepancies.",
    )
    purchase_reconcile_tolerance = fields.Float(
        string="Purchase Reconcile Tolerance (%)",
        default=0.0,
        help="Percentage of tolerance of discrepancy amount vs total amount of the "
        "Purchase Order (in company currency). Leave zero to accept all "
        "discrepancies.",
    )
