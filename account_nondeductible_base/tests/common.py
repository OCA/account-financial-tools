# Copyright 2026 NextERP Romania SRL
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).

from odoo import Command


def nondeductible_tax(tax, account, share=100):
    """Copy of the purchase ``tax`` leaving ``share`` percent of its VAT non
    deductible, booked on ``account``."""
    deductible = tax.invoice_repartition_line_ids.filtered(
        lambda line: line.repartition_type == "tax"
    ).account_id
    lines = [Command.create({"repartition_type": "base"})]
    if share < 100:
        lines.append(
            Command.create(
                {
                    "repartition_type": "tax",
                    "factor_percent": 100 - share,
                    "account_id": deductible.id,
                }
            )
        )
    lines.append(
        Command.create(
            {
                "repartition_type": "tax",
                "factor_percent": share,
                "account_id": account.id,
                "use_in_tax_closing": False,
            }
        )
    )
    return tax.copy(
        {
            "name": f"{tax.name} {share}% non deductible",
            "invoice_repartition_line_ids": [Command.clear()] + lines,
            "refund_repartition_line_ids": [Command.clear()] + lines,
        }
    )
