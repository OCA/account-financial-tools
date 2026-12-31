# Copyright 2026 Saad Elbahi
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from contextvars import ContextVar

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.sql import column_exists

REVIEWER_GROUP = "account_move_review.group_account_move_reviewer"

PROTECTED_REVIEW_FIELDS = frozenset(
    {
        "checked",
        "review_returned",
        "reviewed_by_id",
        "reviewed_date",
        "review_notes",
    }
)

_INTERNAL_POST_AUTOCHECK = ContextVar(
    "_account_move_review_post_autocheck", default=False
)
_INTERNAL_REVIEW_WRITE = ContextVar(
    "_account_move_review_internal_write", default=False
)


class AccountMove(models.Model):
    _inherit = "account.move"

    review_returned = fields.Boolean(
        string="Returned for Revision",
        copy=False,
        index=True,
        readonly=True,
    )
    reviewed_by_id = fields.Many2one(
        "res.users", string="Reviewed By", copy=False, readonly=True
    )
    reviewed_date = fields.Datetime(string="Reviewed On", copy=False, readonly=True)
    review_notes = fields.Text(copy=False, readonly=True)
    restrict_draft_to_reviewers = fields.Boolean(
        related="company_id.restrict_move_draft_to_reviewers",
    )
    is_move_reviewer = fields.Boolean(compute="_compute_is_move_reviewer")

    def _auto_init(self):
        if not column_exists(self.env.cr, "account_move", "review_returned"):
            self.env.cr.execute(
                "ALTER TABLE account_move "
                "ADD COLUMN review_returned BOOLEAN DEFAULT FALSE"
            )
        return super()._auto_init()

    def _is_move_reviewer(self):
        return self.env.su or self.env.user.has_group(REVIEWER_GROUP)

    @api.depends_context("uid")
    def _compute_is_move_reviewer(self):
        is_reviewer = self._is_move_reviewer()
        for move in self:
            move.is_move_reviewer = is_reviewer

    def _default_review_recipient(self):
        self.ensure_one()
        root = self.env.ref("base.user_root", raise_if_not_found=False)
        creator = self.create_uid
        if creator and creator.active and not creator.share and creator != root:
            return creator
        return False

    @api.model_create_multi
    def create(self, vals_list):
        if (
            not self.env.su
            and not _INTERNAL_REVIEW_WRITE.get()
            and not self._is_move_reviewer()
        ):
            for vals in vals_list:
                if any(vals.get(fname) for fname in PROTECTED_REVIEW_FIELDS):
                    raise AccessError(
                        _("Only entry reviewers can modify review fields.")
                    )
        return super().create(vals_list)

    def write(self, vals):
        touched = PROTECTED_REVIEW_FIELDS.intersection(vals)
        if (
            touched
            and not self.env.su
            and not _INTERNAL_REVIEW_WRITE.get()
            and not self._is_move_reviewer()
        ):
            if not (touched == {"checked"} and _INTERNAL_POST_AUTOCHECK.get()):
                raise AccessError(_("Only entry reviewers can modify review fields."))
        return super().write(vals)

    def button_set_checked(self):
        if not self._is_move_reviewer():
            raise AccessError(_("Only entry reviewers can mark entries as checked."))
        if any(move.state != "posted" for move in self):
            raise UserError(_("Only posted entries can be marked as checked."))
        moves = self.filtered(lambda m: not m.checked or m.review_returned)
        res = super().button_set_checked()
        if moves:
            token = _INTERNAL_REVIEW_WRITE.set(True)
            try:
                moves.write(
                    {
                        "review_returned": False,
                        "reviewed_by_id": self.env.user.id,
                        "reviewed_date": fields.Datetime.now(),
                    }
                )
            finally:
                _INTERNAL_REVIEW_WRITE.reset(token)
        return res

    def action_open_reset_draft_wizard(self):
        self.ensure_one()
        if not self._is_move_reviewer():
            raise AccessError(
                _("Only entry reviewers can reset posted entries to draft.")
            )
        if self.state != "posted":
            raise UserError(
                _("Only posted entries can be reset via the review wizard.")
            )
        recipient = self._default_review_recipient()
        return {
            "name": _("Reset to Draft"),
            "type": "ir.actions.act_window",
            "res_model": "account.move.review.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_move_id": self.id,
                "default_recipient_user_id": recipient.id if recipient else False,
            },
        }

    def button_draft(self):
        if (
            any(
                move.state == "posted"
                and move.company_id.restrict_move_draft_to_reviewers
                for move in self
            )
            and not self._is_move_reviewer()
        ):
            raise AccessError(
                _("Only entry reviewers can reset posted entries to draft.")
            )
        res = super().button_draft()
        checked_moves = self.filtered("checked")
        if checked_moves:
            token = _INTERNAL_REVIEW_WRITE.set(True)
            try:
                checked_moves.write({"checked": False})
            finally:
                _INTERNAL_REVIEW_WRITE.reset(token)
        return res

    def _post(self, soft=True):
        post_token = _INTERNAL_POST_AUTOCHECK.set(True)
        try:
            posted = super()._post(soft=soft)
        finally:
            _INTERNAL_POST_AUTOCHECK.reset(post_token)

        write_token = _INTERNAL_REVIEW_WRITE.set(True)
        try:
            if not self._is_move_reviewer():
                to_uncheck = posted.filtered(
                    lambda m: m.checked
                    and m.company_id.restrict_move_draft_to_reviewers
                )
                if to_uncheck:
                    to_uncheck.write({"checked": False})
            returned = posted.filtered("review_returned")
            if returned:
                returned.write({"review_returned": False})
        finally:
            _INTERNAL_REVIEW_WRITE.reset(write_token)
        return posted


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    move_checked = fields.Boolean(
        string="Checked",
        related="move_id.checked",
        store=True,
        index=True,
        readonly=True,
    )
    move_review_returned = fields.Boolean(
        string="Returned for Revision",
        related="move_id.review_returned",
        store=True,
        index=True,
        readonly=True,
    )

    def _auto_init(self):
        if not column_exists(self.env.cr, "account_move_line", "move_checked"):
            self.env.cr.execute(
                "ALTER TABLE account_move_line "
                "ADD COLUMN move_checked BOOLEAN DEFAULT FALSE"
            )
        if not column_exists(self.env.cr, "account_move_line", "move_review_returned"):
            self.env.cr.execute(
                "ALTER TABLE account_move_line "
                "ADD COLUMN move_review_returned BOOLEAN DEFAULT FALSE"
            )
        return super()._auto_init()
