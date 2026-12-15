import tomllib
import unittest

from tidyplan.rules import Rule, RuleError, RuleSet, check_dest, dumps, render_dest, ruleset_from_dict

OLD = 1_700_000_000.0
NOW = OLD + 10 * 86400


class DestTests(unittest.TestCase):
    def test_normalizes_separators(self):
        self.assertEqual(check_dest("Documents\\Invoices/"), "Documents/Invoices")

    def test_rejects_escapes_and_absolute_paths(self):
        bad_dests = ["../Elsewhere", "a/../../b", "/etc", "C:/Windows", "C:\\Users", "~/Desktop", "", ".",
                     ".tidyplan/x"]
        for bad in bad_dests:
            with self.subTest(bad=bad), self.assertRaises(RuleError):
                check_dest(bad)

    def test_rejects_unknown_placeholder(self):
        with self.assertRaises(RuleError):
            check_dest("Images/{camera}")

    def test_renders_placeholders(self):
        self.assertEqual(render_dest("Images/{year}/{month}/{ext}", "a.PNG", OLD), "Images/2023/11/png")
        self.assertEqual(render_dest("Misc/{ext}", "README", OLD), "Misc/no-extension")


class MatchTests(unittest.TestCase):
    def test_all_conditions_must_hold(self):
        rule = Rule(name="Invoices", dest="Invoices", extensions=["PDF", ".pdf"], name_contains=["Factura", "invoice"])
        self.assertEqual(rule.extensions, ["pdf"])
        self.assertTrue(rule.matches("FACTURA-11.pdf", 10, OLD, NOW))
        self.assertFalse(rule.matches("factura.png", 10, OLD, NOW))
        self.assertFalse(rule.matches("photo.pdf", 10, OLD, NOW))

    def test_size_age_and_regex(self):
        rule = Rule(name="Big old", dest="Old", name_regex=r"^backup", min_size=100, older_than_days=5)
        self.assertTrue(rule.matches("backup-1.tar", 200, OLD, NOW))
        self.assertFalse(rule.matches("backup-1.tar", 50, OLD, NOW))
        self.assertFalse(rule.matches("backup-1.tar", 200, NOW - 86400, NOW))
        self.assertFalse(rule.matches("my-backup.tar", 200, OLD, NOW))
        fresh = Rule(name="Fresh", dest="Fresh", extensions=["txt"], newer_than_days=1, max_size=5)
        self.assertTrue(fresh.matches("a.txt", 5, NOW - 3600, NOW))
        self.assertFalse(fresh.matches("a.txt", 6, NOW - 3600, NOW))
        self.assertFalse(fresh.matches("a.txt", 5, OLD, NOW))

    def test_rule_that_matches_everything_is_refused(self):
        with self.assertRaises(RuleError):
            Rule(name="All", dest="All")

    def test_bad_regex_is_explained(self):
        with self.assertRaisesRegex(RuleError, "name_regex"):
            Rule(name="Bad", dest="X", name_regex="(")

    def test_first_match_wins(self):
        rs = RuleSet(rules=[Rule(name="A", dest="A", name_contains=["x"]),
                            Rule(name="B", dest="B", extensions=["pdf"])])
        self.assertEqual(rs.first_match("x.pdf", 1, OLD, NOW).name, "A")
        self.assertEqual(rs.first_match("y.pdf", 1, OLD, NOW).name, "B")
        self.assertIsNone(rs.first_match("y.png", 1, OLD, NOW))

    def test_folders_drop_placeholders(self):
        rs = RuleSet(rules=[Rule(name="A", dest="Images/{year}", extensions=["png"]),
                            Rule(name="B", dest="Images", extensions=["jpg"])])
        self.assertEqual(rs.folders(), ["Images"])


class FileTests(unittest.TestCase):
    def test_parses_sizes_and_settings(self):
        rs = ruleset_from_dict({
            "settings": {"min_age_seconds": 0, "confidence": 0.5},
            "rule": [{"name": "Big", "dest": "Big", "extensions": "iso", "min_size": "1.5 GB", "max_size": 10}],
        })
        self.assertEqual(rs.settings.min_age_seconds, 0)
        self.assertEqual(rs.rules[0].extensions, ["iso"])
        self.assertEqual(rs.rules[0].min_size, int(1.5 * 1024**3))
        self.assertEqual(rs.rules[0].max_size, 10)

    def test_clear_errors(self):
        cases = [
            ({"rule": [{"name": "A", "dest": "A", "extensions": ["x"], "colour": "red"}]}, "unknown key"),
            ({"rule": [{"name": "A", "extensions": ["x"]}]}, "no dest"),
            ({"rule": [{"name": "A", "dest": "A", "extensions": [1]}]}, "list of text"),
            ({"rule": [{"name": "A", "dest": "A", "extensions": ["x"], "min_size": "huge"}]}, "size"),
            ({"rule": [{"name": "A", "dest": "A", "extensions": ["x"]},
                       {"name": "a", "dest": "B", "extensions": ["y"]}]}, "unique"),
            ({"settings": {"confidence": 2}}, "between 0 and 1"),
            ({"settings": {"min_age_seconds": -1}}, "min_age_seconds"),
            ({"settings": {"speed": 1}}, "unknown key"),
        ]
        for data, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(RuleError, message):
                ruleset_from_dict(data)

    def test_dumps_round_trips(self):
        rs = RuleSet(rules=[
            Rule(name='Quotes "and" \\ slashes', dest="Docs/{year}", extensions=["pdf"],
                 name_contains=["año", "tab\t"]),
            Rule(name="Learned: Uni", dest="Uni", name_regex=r"\d+", min_size=5, older_than_days=2.5, learned=True),
        ])
        text = dumps(rs, header="hello\nworld")
        again = ruleset_from_dict(tomllib.loads(text))
        self.assertEqual([r.to_dict() for r in again.rules], [r.to_dict() for r in rs.rules])
        self.assertTrue(text.startswith("# hello\n# world\n"))


if __name__ == "__main__":
    unittest.main()
