import unittest
from collections import Counter

from data.tasks import DEFECT_MIX, TASKS
from src import patch as patchlib
from src.defects import INJECTORS


class TestCorpusIntegrity(unittest.TestCase):
    def test_every_edit_anchor_is_unique(self):
        """An ambiguous anchor would silently edit the wrong place and invalidate the run."""
        for task in TASKS:
            base = task.base()
            for path, find, _ in list(task.edits) + list(task.gold_edits or []):
                self.assertIn(path, base, task.id)
                self.assertEqual(base[path].count(find), 1, "%s: %r" % (task.id, find[:40]))

    def test_task_ids_are_unique(self):
        ids = [task.id for task in TASKS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_task_changes_the_tree(self):
        for task in TASKS:
            self.assertNotEqual(task.workspace(), task.base(), task.id)
            self.assertNotEqual(task.gold(), task.base(), task.id)

    def test_wrong_intent_tasks_really_are_wrong(self):
        for task in TASKS:
            if task.intent_correct:
                self.assertEqual(task.workspace(), task.gold(), task.id)
            else:
                self.assertNotEqual(task.workspace(), task.gold(), task.id)

    def test_declared_defect_mix_matches_the_corpus(self):
        self.assertEqual(Counter(task.defect for task in TASKS), Counter(DEFECT_MIX))

    def test_every_defect_class_is_exercised(self):
        self.assertEqual(set(DEFECT_MIX), set(INJECTORS))

    def test_dropped_hunk_tasks_have_more_than_one_hunk(self):
        """Otherwise the injector would silently fall back and the class would be empty."""
        for task in TASKS:
            if task.defect in ("dropped_hunk", "stale_context"):
                text = patchlib.generate(task.base(), task.workspace())
                expected = 2 if task.defect == "dropped_hunk" else 1
                self.assertGreaterEqual(patchlib.hunk_count(text), expected, task.id)


if __name__ == "__main__":
    unittest.main()
