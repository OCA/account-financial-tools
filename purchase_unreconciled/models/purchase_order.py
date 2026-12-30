# Copyright 2019-21 ForgeFlow S.L..
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from dateutil.relativedelta import relativedelta

from odoo import api, exceptions, fields, models
from odoo.fields import Domain
from odoo.tools import float_is_zero


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    unreconciled = fields.Boolean(
        compute="_compute_unreconciled",
        search="_search_unreconciled",
        help="Indicates that a confirmed Purchase Order has an unaccrued "
        "discrepancy between received stock move values (or received quantities "
        "for non-stocked/dropship lines) and posted vendor bills.",
    )
    amount_unreconciled = fields.Float(
        compute="_compute_unreconciled",
        digits="Account",
        help="Net discrepancy in company currency: received value minus posted "
        "vendor bill value minus active accrual entries. Positive means "
        "received not billed; negative means billed not received.",
    )
    purchase_accrual_move_ids = fields.Many2many(
        comodel_name="account.move",
        relation="purchase_order_accrual_move_rel",
        column1="purchase_order_id",
        column2="move_id",
        string="Accrual Entries",
        copy=False,
        readonly=True,
    )

    @api.model
    def _get_posted_bill_lines(self, order_line):
        return order_line.invoice_lines.filtered(
            lambda line: line.move_id.state == "posted"
            and line.display_type == "product"
            and line.move_id.move_type in ("in_invoice", "in_refund", "in_receipt")
        )

    def _get_po_line_unit_price_company(self, order_line):
        self.ensure_one()
        if order_line.product_qty:
            unit_price = order_line.price_subtotal / order_line.product_qty
        else:
            unit_price = order_line.price_unit_discounted
        company_currency = self.company_id.currency_id
        if self.currency_id and self.currency_id != company_currency:
            conv_date = self.date_order or fields.Date.context_today(self)
            unit_price = self.currency_id._convert(
                unit_price, company_currency, self.company_id, conv_date, round=False
            )
        return unit_price

    def _get_po_line_discrepancy(self, order_line):
        """Return (line_discrepancy_company_curr, has_qty_gap, posted_bill_lines)."""
        self.ensure_one()
        posted_bill_lines = self._get_posted_bill_lines(order_line)
        billed_qty = 0.0
        for inv_line in posted_bill_lines:
            qty = inv_line.product_uom_id._compute_quantity(
                inv_line.quantity, order_line.product_uom_id, rounding_method="HALF-UP"
            )
            if inv_line.move_id.move_type == "in_refund":
                billed_qty -= qty
            else:
                billed_qty += qty
        billed_value = sum(posted_bill_lines.mapped("balance"))
        qty_diff = order_line.qty_received - billed_qty
        rounding = order_line.product_uom_id.rounding or 0.01
        has_qty_gap = not float_is_zero(qty_diff, precision_rounding=rounding)
        unit_price_company = self._get_po_line_unit_price_company(order_line)

        if order_line.qty_received_method == "stock_moves":
            done_moves = order_line._get_po_line_moves().filtered(
                lambda m: m.state == "done"
            )
            if not done_moves:
                received_value = (
                    order_line.qty_received * unit_price_company
                    if has_qty_gap
                    else billed_value
                )
            else:
                received_value = self._compute_stock_moves_received_value(
                    order_line, done_moves, unit_price_company
                )
                has_valued_move = any(m.is_in or m.is_out for m in done_moves)
                if not has_qty_gap and not has_valued_move:
                    received_value = billed_value
            return (received_value - billed_value, has_qty_gap, posted_bill_lines)

        # Manual receipt method (e.g. service lines): no stock.move valuation.
        if not has_qty_gap:
            return (0.0, False, posted_bill_lines)
        if float_is_zero(order_line.qty_received, precision_rounding=rounding):
            return (-billed_value, True, posted_bill_lines)
        if qty_diff > 0:
            return (qty_diff * unit_price_company, True, posted_bill_lines)
        if not float_is_zero(billed_qty, precision_rounding=rounding):
            return ((billed_value / billed_qty) * qty_diff, True, posted_bill_lines)
        return (qty_diff * unit_price_company, True, posted_bill_lines)

    @api.model
    def _compute_stock_moves_received_value(
        self, order_line, done_moves, unit_price_company
    ):
        received_value = 0.0
        for move in done_moves:
            if move._is_purchase_return():
                if move.origin_returned_move_id and not move.to_refund:
                    continue
                if move.is_out:
                    received_value -= move.value
                else:
                    qty = move.product_uom._compute_quantity(
                        move.quantity,
                        order_line.product_uom_id,
                        rounding_method="HALF-UP",
                    )
                    received_value -= qty * unit_price_company
            elif (
                move.origin_returned_move_id
                and move.origin_returned_move_id._is_dropshipped()
                and not move._is_dropshipped_returned()
            ):
                continue
            elif (
                move.origin_returned_move_id
                and move.origin_returned_move_id._is_purchase_return()
                and not move.to_refund
            ):
                continue
            elif move.is_in:
                received_value += move.value
            else:
                # Dropship moves keep value=0 in Odoo 19 community stock_account.
                qty = move.product_uom._compute_quantity(
                    move.quantity,
                    order_line.product_uom_id,
                    rounding_method="HALF-UP",
                )
                received_value += qty * unit_price_company
        return received_value

    def _get_active_accrued_amount(self, as_of_date=None):
        """Return net accrued amount still effective on as_of_date (company curr).

        A posted non-reversal accrual move is active while it has no posted
        reversal move dated on or before ``as_of_date``.
        """
        self.ensure_one()
        accrual_account = self.company_id.purchase_reconcile_account_id
        if not accrual_account or not self.purchase_accrual_move_ids:
            return 0.0
        target_date = as_of_date or fields.Date.context_today(self)
        active_amount = 0.0
        for move in self.purchase_accrual_move_ids:
            if move.state != "posted" or move.reversed_entry_id:
                continue
            if move.date and move.date > target_date:
                continue
            is_reversed = any(
                rev.state != "cancel" and rev.date and rev.date <= target_date
                for rev in move.reversal_move_ids
            )
            if is_reversed:
                continue
            accrual_lines = move.line_ids.filtered(
                lambda line, acc=accrual_account: line.account_id == acc
            )
            active_amount += -sum(accrual_lines.mapped("balance"))
        return self.company_id.currency_id.round(active_amount)

    def _get_unreconciled_summary(self, as_of_date=None):
        self.ensure_one()
        empty_amls = self.env["account.move.line"]
        if self.state != "purchase":
            return {
                "raw_amount": 0.0,
                "active_accrued": 0.0,
                "amount_unreconciled": 0.0,
                "has_qty_gap": False,
                "unreconciled": False,
                "posted_bill_lines": empty_amls,
            }
        company_currency = self.company_id.currency_id
        raw_amount = 0.0
        has_qty_gap = False
        posted_bill_lines = empty_amls
        accountable_lines = self.order_line.filtered(
            lambda line: not line.display_type
            and not line.is_downpayment
            and line.product_id
        )
        for line in accountable_lines:
            line_diff, line_qty_gap, line_bill_lines = self._get_po_line_discrepancy(
                line
            )
            raw_amount += line_diff
            has_qty_gap = has_qty_gap or line_qty_gap
            posted_bill_lines |= line_bill_lines
        raw_amount = company_currency.round(raw_amount)
        if company_currency.is_zero(raw_amount) and not has_qty_gap:
            return {
                "raw_amount": 0.0,
                "active_accrued": 0.0,
                "amount_unreconciled": 0.0,
                "has_qty_gap": False,
                "unreconciled": False,
                "posted_bill_lines": posted_bill_lines,
            }
        active_accrued = self._get_active_accrued_amount(as_of_date=as_of_date)
        net_amount = company_currency.round(raw_amount - active_accrued)
        return {
            "raw_amount": raw_amount,
            "active_accrued": active_accrued,
            "amount_unreconciled": net_amount,
            "has_qty_gap": has_qty_gap,
            "unreconciled": not company_currency.is_zero(net_amount),
            "posted_bill_lines": posted_bill_lines,
        }

    @api.depends(
        "state",
        "currency_id",
        "date_order",
        "order_line.product_qty",
        "order_line.price_subtotal",
        "order_line.qty_received",
        "order_line.move_ids.state",
        "order_line.move_ids.value",
        "order_line.move_ids.quantity",
        "order_line.invoice_lines.move_id.state",
        "order_line.invoice_lines.balance",
        "order_line.invoice_lines.quantity",
        "purchase_accrual_move_ids.state",
        "purchase_accrual_move_ids.date",
        "purchase_accrual_move_ids.reversal_move_ids.state",
        "purchase_accrual_move_ids.reversal_move_ids.date",
        "company_id.purchase_reconcile_account_id",
    )
    def _compute_unreconciled(self):
        for rec in self:
            summary = rec._get_unreconciled_summary()
            rec.unreconciled = summary["unreconciled"]
            rec.amount_unreconciled = summary["amount_unreconciled"]

    def _search_unreconciled(self, operator, value):
        if operator in ("=", "!="):
            if not isinstance(value, bool):
                raise ValueError(self.env._("Unsupported search operator"))
            matches_unreconciled = value if operator == "=" else not value
        elif operator in ("in", "not in"):
            try:
                values = (value,) if isinstance(value, bool) else tuple(value)
            except TypeError:
                values = ()
            if len(values) != 1 or not isinstance(values[0], bool):
                raise ValueError(self.env._("Unsupported search operator"))
            matches_unreconciled = values[0] if operator == "in" else not values[0]
        else:
            return NotImplemented
        candidates = self.search(
            [
                ("state", "=", "purchase"),
                ("company_id", "in", self.env.companies.ids),
            ]
        )
        unreconciled_po_ids = candidates.filtered(lambda po: po.unreconciled).ids
        if matches_unreconciled:
            return Domain("id", "in", unreconciled_po_ids)
        return Domain("id", "not in", unreconciled_po_ids)

    def action_view_unreconciled(self):
        self.ensure_one()
        summary = self._get_unreconciled_summary()
        action = self.env.ref("account.action_account_moves_all")
        action_dict = action.read()[0]
        action_dict["name"] = self.env._("Related Bill Journal Items")
        action_dict["domain"] = [("id", "in", summary["posted_bill_lines"].ids)]
        return action_dict

    def action_view_accrual_moves(self):
        self.ensure_one()
        moves = self.purchase_accrual_move_ids | (
            self.purchase_accrual_move_ids.reversal_move_ids
        )
        return {
            "name": self.env._("Accrual Entries"),
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", moves.ids)],
        }

    def _get_accrual_wizard_vals(self, summary):
        self.ensure_one()
        writeoff_date = self.env.context.get("writeoff_date")
        accrual_date = (
            fields.Date.to_date(writeoff_date)
            if writeoff_date
            else fields.Date.context_today(self)
        )
        vals = {
            "account_id": self.company_id.purchase_reconcile_account_id.id,
            "journal_id": self.company_id.purchase_reconcile_journal_id.id,
            "date": accrual_date,
            "reversal_date": accrual_date + relativedelta(days=1),
        }
        return vals

    def action_reconcile(self):
        self.ensure_one()
        if (
            not self.company_id.purchase_reconcile_account_id
            or not self.company_id.purchase_reconcile_journal_id
        ):
            raise exceptions.ValidationError(
                self.env._(
                    "The accrual account and journal for purchases are missing. An "
                    "accountant must fill that information."
                )
            )
        summary = self._get_unreconciled_summary()
        res = {}
        if summary["unreconciled"]:
            wizard_ctx = {
                "active_model": "purchase.order",
                "active_ids": self.ids,
                "active_id": self.id,
            }
            wizard_vals = self._get_accrual_wizard_vals(summary)
            # Only accrue the incremental delta when active accruals already exist.
            use_manual_amount = bool(
                summary["active_accrued"] or not summary["has_qty_gap"]
            )
            if use_manual_amount:
                wizard_vals["amount"] = summary["amount_unreconciled"]
            wizard = (
                self.env["account.accrued.orders.wizard"]
                .with_context(**wizard_ctx)
                .create(wizard_vals)
            )
            move_vals, _orders = wizard._compute_move_vals()
            # Open wizard for review when qty matches (pure valuation adjustment).
            if not summary["has_qty_gap"] and not summary["active_accrued"]:
                return {
                    "name": self.env._("Make Accrual Entries"),
                    "type": "ir.actions.act_window",
                    "res_model": "account.accrued.orders.wizard",
                    "res_id": wizard.id,
                    "view_mode": "form",
                    "target": "new",
                    "context": {**self.env.context, **wizard_ctx},
                }
            if not move_vals.get("line_ids"):
                wizard.amount = summary["amount_unreconciled"]
            res = wizard.create_entries()
            created_moves = self.env["account.move"].search(res["domain"])
            forward_moves = created_moves.filtered(lambda m: not m.reversed_entry_id)
            if forward_moves:
                self.purchase_accrual_move_ids |= forward_moves
        if self.env.context.get("bypass_unreconciled", False):
            super().button_lock()
        return res

    def reconcile_criteria(self):
        """Return whether PO should auto-accrue on lock."""
        self.ensure_one()
        return self.unreconciled and self.company_id.purchase_lock_auto_reconcile

    def button_lock(self):
        for rec in self:
            if rec.reconcile_criteria():
                exception_msg = rec.unreconciled_exception_msg()
                if exception_msg:
                    return rec.purchase_unreconciled_exception(exception_msg)
        for rec in self:
            if rec.reconcile_criteria():
                res = rec.action_reconcile()
                if (
                    isinstance(res, dict)
                    and res.get("res_model") == "account.accrued.orders.wizard"
                ):
                    return res
        return super().button_lock()

    def purchase_unreconciled_exception(self, exception_msg=None):
        """Open warning wizard when PO discrepancy exceeds configured tolerance."""
        self.ensure_one()
        if exception_msg:
            return (
                self.env["purchase.unreconciled.exceeded.wiz"]
                .create(
                    {
                        "exception_msg": exception_msg,
                        "purchase_id": self.id,
                        "origin_reference": f"purchase.order,{self.id}",
                        "continue_method": "action_reconcile",
                    }
                )
                .action_show()
            )
        return False

    def unreconciled_exception_msg(self):
        self.ensure_one()
        exception_msg = ""
        company_currency = self.company_id.currency_id
        amount_total = self.amount_total
        if self.currency_id and company_currency != self.currency_id:
            amount_total = self.currency_id._convert(
                amount_total,
                company_currency,
                self.company_id,
                fields.Date.context_today(self),
            )
        tolerance = self.company_id.purchase_reconcile_tolerance
        if (
            tolerance
            and amount_total
            and abs(self.amount_unreconciled / amount_total) >= tolerance / 100.0
        ):
            params = {
                "amount_unreconciled": self.amount_unreconciled,
                "amount_allowed": company_currency.round(
                    amount_total * tolerance / 100.0
                ),
            }
            exception_msg = self.env._(
                "Finance Warning: \nUnreconciled amount is too high. Total "
                "unreconciled amount: %(amount_unreconciled)s Maximum unreconciled "
                "amount accepted: %(amount_allowed)s ",
                **params,
            )
        return exception_msg
