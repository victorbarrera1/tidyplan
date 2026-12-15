import unittest

from tests.helpers import OLD, TempDirCase
from tidyplan import plan
from tidyplan.models import Guess, Model
from tidyplan.rules import Rule, RuleSet
from tidyplan.scan import scan


class FixedModel(Model):
    name = "fixed"

    def __init__(self, answers):
        self.answers = answers
        self.seen = None

    def classify(self, samples, folders):
        self.seen = (samples, folders)
        return [Guess(s.rel, *self.answers.get(s.rel, (None, 0.0, "unknown"))) for s in samples]


class PlanTests(TempDirCase):
    def build(self, ruleset, model=None, **kw):
        files, skipped = scan(self.root, rules_file="tidyplan.toml", min_age_seconds=0)
        return plan.build(self.root, files, skipped, ruleset, model, now=OLD + 86400, **kw)

    def ruleset(self):
        return RuleSet(rules=[Rule(name="Invoices", dest="Docs/Invoices/{year}", name_contains=["factura"]),
                              Rule(name="Images", dest="Images", extensions=["png"])])

    def test_rules_then_model_then_keep(self):
        for name in ["factura-1.pdf", "cat.png", "notes.md", "mystery.bin", "maybe.txt"]:
            self.make(name, "hello")
        model = FixedModel({"notes.md": ("Docs/Notes", 0.9, "markdown notes"),
                            "maybe.txt": ("Docs", 0.4, "could be anything")})
        built = self.build(self.ruleset(), model)
        by = {i.src: i for i in built.items}
        self.assertEqual((by["factura-1.pdf"].dest, by["factura-1.pdf"].by), ("Docs/Invoices/2023", "rule"))
        self.assertEqual((by["notes.md"].action, by["notes.md"].dest), ("move", "Docs/Notes"))
        self.assertEqual(by["maybe.txt"].action, "keep")
        self.assertIn("0.40 < 0.70", by["maybe.txt"].reason)
        self.assertEqual((by["mystery.bin"].action, by["mystery.bin"].dest), ("keep", None))
        samples, folders = model.seen
        self.assertEqual(sorted(s.rel for s in samples), ["maybe.txt", "mystery.bin", "notes.md"])
        self.assertEqual(folders, ["Docs/Invoices", "Images"])
        self.assertEqual(samples[0].text, "")  # contents stay private unless asked

    def test_share_text_is_opt_in(self):
        self.make("notes.md", "quarterly numbers")
        model = FixedModel({})
        self.build(RuleSet(), model, share_text=True)
        self.assertEqual(model.seen[0][0].text, "quarterly numbers")

    def test_without_model_everything_unmatched_stays(self):
        self.make("notes.md")
        built = self.build(self.ruleset(), None)
        self.assertEqual([(i.action, i.reason) for i in built.items], [("keep", "no rule matched")])

    def test_save_load_and_render(self):
        self.make("factura-1.pdf")
        self.make("mystery.bin")
        self.make(".hidden")
        built = self.build(self.ruleset(), None)
        plan.save(built, self.root)
        again = plan.load(self.root)
        self.assertEqual(again.items, built.items)
        text = plan.render(again)
        self.assertIn("1 to move into 1 folders, 1 to keep", text)
        self.assertIn("Docs/Invoices/2023/  (1)", text)
        self.assertIn("1 file(s) not looked at", text)
        self.assertIn(".hidden", plan.render(again, show_skipped=True))

    def test_load_without_plan(self):
        with self.assertRaisesRegex(FileNotFoundError, "tidyplan plan"):
            plan.load(self.root)


if __name__ == "__main__":
    unittest.main()
