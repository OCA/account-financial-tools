# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestAccountMoveTemplateLineSequence(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = cls.company_data["default_account_revenue"]
        cls.template = cls.env["account.move.template"].create(
            {
                "name": "Sequence Template",
                "journal_id": cls.company_data["default_journal_misc"].id,
                "line_ids": [
                    Command.create(cls._line_vals(f"L{seq}", seq)) for seq in (1, 2, 3)
                ],
            }
        )

    @classmethod
    def _line_vals(cls, name, sequence):
        return {
            "name": name,
            "sequence": sequence,
            "account_id": cls.account.id,
            "move_line_type": "dr",
        }

    def _line(self, name):
        return self.template.line_ids.filtered(lambda line: line.name == name)

    def _names_by_sequence(self):
        self.env.flush_all()
        return [line.name for line in self.template.line_ids.sorted("sequence")]

    def test_constraint_deferred(self):
        self.env.cr.execute(
            """
            SELECT condeferrable, condeferred
            FROM pg_constraint
            WHERE conname = 'account_move_template_line_sequence_template_uniq'
            """
        )
        self.assertEqual(self.env.cr.fetchone(), (True, True))

    def test_insert_line_and_renumber(self):
        self.template.write(
            {
                "line_ids": [
                    Command.update(line.id, {"sequence": line.sequence + 1})
                    for line in self.template.line_ids.filtered(
                        lambda line: line.sequence >= 2
                    )
                ]
                + [Command.create(self._line_vals("NEW", 2))]
            }
        )
        self.assertEqual(self._names_by_sequence(), ["L1", "NEW", "L2", "L3"])

    def test_swap_sequences(self):
        self.template.write(
            {
                "line_ids": [
                    Command.update(self._line("L1").id, {"sequence": 2}),
                    Command.update(self._line("L2").id, {"sequence": 1}),
                ]
            }
        )
        self.assertEqual(self._names_by_sequence(), ["L2", "L1", "L3"])

    def test_delete_and_reuse_sequence(self):
        self.template.write(
            {
                "line_ids": [
                    Command.update(self._line("L3").id, {"sequence": 2}),
                    Command.delete(self._line("L2").id),
                ]
            }
        )
        self.assertEqual(self._names_by_sequence(), ["L1", "L3"])

    def test_duplicate_sequence_template_write(self):
        with self.assertRaisesRegex(ValidationError, "Sequence Template"):
            self.template.write(
                {"line_ids": [Command.update(self._line("L1").id, {"sequence": 2})]}
            )

    def test_duplicate_sequence_line_write(self):
        with self.assertRaises(ValidationError):
            self._line("L1").sequence = 2

    def test_duplicate_sequence_line_create(self):
        with self.assertRaises(ValidationError):
            self.env["account.move.template.line"].create(
                dict(self._line_vals("DUP", 3), template_id=self.template.id)
            )

    def test_duplicate_sequence_template_create(self):
        with self.assertRaises(ValidationError):
            self.env["account.move.template"].create(
                {
                    "name": "Duplicate Template",
                    "journal_id": self.company_data["default_journal_misc"].id,
                    "line_ids": [
                        Command.create(self._line_vals("A", 1)),
                        Command.create(self._line_vals("B", 1)),
                    ],
                }
            )
