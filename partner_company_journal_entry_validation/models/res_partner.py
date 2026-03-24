# Copyright 2026 Heliconia Solutions Pvt. Ltd.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, models
from odoo.exceptions import ValidationError


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.constrains("company_id")
    def _check_partner_company_consistency(self):
        partners = self.filtered("company_id")
        if not partners:
            return

        partner_company_ids = self._get_partner_company_ids_from_moves(partners)
        Company = self.env["res.company"].sudo().with_context(active_test=False)
        for partner in partners:
            company_ids = partner_company_ids.get(partner.id, set())
            if not company_ids:
                continue
            allowed_company_ids = set(
                Company.search([("id", "child_of", partner.company_id.id)]).ids
            )
            incompatible_ids = company_ids - allowed_company_ids
            if incompatible_ids:
                incompatible_names = ", ".join(
                    Company.browse(sorted(incompatible_ids)).mapped("display_name")
                )
                raise ValidationError(
                    self.env._(
                        "You can't set company %(company)s on partner %(partner)s "
                        "because journal entries exist in incompatible companies: "
                        "%(incompatible)s.",
                        company=partner.company_id.display_name,
                        partner=partner.display_name,
                        incompatible=incompatible_names,
                    )
                )

    def _get_partner_company_ids_from_moves(self, partners):
        """Return a map {partner_id: set(company_ids)} from moves and move lines."""
        partner_company_ids = {}
        for model in ("account.move.line", "account.move"):
            for partner, company_id in (
                self.env[model]
                .sudo()
                ._read_group(
                    domain=[("partner_id", "in", partners.ids)],
                    groupby=["partner_id", "company_id"],
                )
            ):
                if not company_id:
                    continue
                partner_company_ids.setdefault(partner.id, set()).add(company_id.id)
        return partner_company_ids
