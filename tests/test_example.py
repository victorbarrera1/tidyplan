import tomllib
import unittest
from pathlib import Path

from tidyplan import rules

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "tidyplan.toml"


class ExampleTests(unittest.TestCase):
    def test_example_rules_file_is_valid(self):
        ruleset = rules.load(EXAMPLE)
        self.assertGreaterEqual(len(ruleset.rules), 5)
        self.assertEqual(ruleset.rules[0].name, "Invoices and receipts")

    def test_example_rules_survive_a_round_trip(self):
        ruleset = rules.load(EXAMPLE)
        again = rules.ruleset_from_dict(tomllib.loads(rules.dumps(ruleset)))
        self.assertEqual([r.to_dict() for r in again.rules], [r.to_dict() for r in ruleset.rules])


if __name__ == "__main__":
    unittest.main()
