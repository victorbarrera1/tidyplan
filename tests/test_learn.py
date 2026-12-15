import os
import unittest

from tests.helpers import TempDirCase
from tidyplan import journal, learn, plan
from tidyplan.rules import Rule, RuleSet
from tidyplan.scan import scan

RULES = RuleSet(rules=[Rule(name="PDFs", dest="Documents/PDF", extensions=["pdf"])])


class LearnTests(TempDirCase):
    def run_plan(self):
        files, skipped = scan(self.root, rules_file="tidyplan.toml", min_age_seconds=0)
        journal.apply(plan.build(self.root, files, skipped, RULES, None), self.root)

    def move(self, src, dst):
        target = self.root / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.root / src, target)

    def test_finds_corrections_and_drafts_rules(self):
        self.make("calculo-guia-1.pdf", "a")
        self.make("calculo-guia-2.pdf", "bb")
        self.make("paper-transformers.pdf", "ccc")
        self.make("menu.pdf", "dddd")
        self.run_plan()
        self.move("Documents/PDF/calculo-guia-1.pdf", "Uni/Calculo/calculo-guia-1.pdf")
        self.move("Documents/PDF/calculo-guia-2.pdf", "Uni/Calculo/calculo-guia-2.pdf")
        self.move("Documents/PDF/paper-transformers.pdf", "Research/paper-transformers.pdf")
        self.move("Documents/PDF/menu.pdf", "menu.pdf")
        found = learn.corrections(self.root)
        self.assertEqual(sorted((c.name, c.actual) for c in found), [
            ("calculo-guia-1.pdf", "Uni/Calculo"), ("calculo-guia-2.pdf", "Uni/Calculo"),
            ("menu.pdf", ""), ("paper-transformers.pdf", "Research"),
        ])
        rules = {r.dest: r for r in learn.propose(found)}
        self.assertEqual(sorted(rules), ["Research", "Uni/Calculo"])
        self.assertEqual(rules["Uni/Calculo"].name_contains, ["calculo", "guia"])
        self.assertEqual(rules["Research"].name_contains, ["transformers"])
        self.assertTrue(rules["Research"].learned)

    def test_nothing_to_learn(self):
        self.make("a.pdf")
        self.run_plan()
        self.assertEqual(learn.corrections(self.root), [])
        (self.root / "Documents/PDF/a.pdf").unlink()  # deleted, not moved: nothing to learn
        self.assertEqual(learn.corrections(self.root), [])

    def test_undone_runs_are_ignored(self):
        self.make("a.pdf")
        self.run_plan()
        journal.undo(self.root)
        self.assertEqual(learn.corrections(self.root), [])

    def test_names_without_words_are_not_learned(self):
        found = [learn.Correction("2026-11-01.pdf", "Documents/PDF", "Scans", "PDFs")]
        self.assertEqual(learn.propose(found), [])

    def test_merge_puts_learned_rules_first(self):
        learned = [Rule(name="Learned: Uni", dest="Uni", extensions=["pdf"], name_contains=["calculo"], learned=True)]
        merged = learn.merge(RULES, learned)
        self.assertEqual([r.name for r in merged.rules], ["Learned: Uni", "PDFs"])
        again = learn.merge(merged, [Rule(name="Learned: Uni", dest="Uni", extensions=["docx"],
                                          name_contains=["algebra"], learned=True)])
        self.assertEqual(len(again.rules), 2)
        self.assertEqual(again.rules[0].extensions, ["docx", "pdf"])
        self.assertEqual(again.rules[0].name_contains, ["algebra", "calculo"])


if __name__ == "__main__":
    unittest.main()
