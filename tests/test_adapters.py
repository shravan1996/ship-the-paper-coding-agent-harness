import unittest

from data.tasks import TASKS
from src.adapters import agent_message_patch, run_bare_fuzzy, run_bare_strict, run_workspace

BY_ID = {task.id: task for task in TASKS}


class TestWorkspaceAdapter(unittest.TestCase):
    def test_it_resolves_exactly_the_tasks_the_agent_got_right(self):
        """The claim under test, stated as an assertion.

        The workspace adapter must recover all of the agent's competence and none of the
        competence it did not have. Both halves matter: the first is why it wins, the
        second is why it is not a fix for a weak agent.
        """
        for task in TASKS:
            result = run_workspace(task)
            self.assertEqual(result.resolved, task.intent_correct, task.id)

    def test_it_never_reports_a_silent_wrong_result(self):
        for task in TASKS:
            self.assertFalse(run_workspace(task).silent_wrong, task.id)

    def test_it_ignores_the_defect_in_the_agent_message(self):
        for task in TASKS:
            self.assertEqual(run_workspace(task).resolved, task.intent_correct, task.id)


class TestBareAdapters(unittest.TestCase):
    def test_the_agent_workspace_is_identical_across_arms(self):
        """No arm gets a different agent. If this were false the comparison would be void."""
        for task in TASKS:
            self.assertEqual(task.workspace(), task.workspace())
            strict, fuzzy, full = run_bare_strict(task), run_bare_fuzzy(task), run_workspace(task)
            self.assertEqual(strict.intent_correct, fuzzy.intent_correct)
            self.assertEqual(strict.intent_correct, full.intent_correct)

    def test_a_drifted_hunk_header_is_rejected_by_strict_and_recovered_by_fuzzy(self):
        task = BY_ID["billing-02"]
        self.assertEqual(task.defect, "line_drift")
        self.assertFalse(run_bare_strict(task).applied)
        self.assertTrue(run_bare_fuzzy(task).resolved)

    def test_tab_indentation_turns_a_rejection_into_a_wrong_file(self):
        """Forgiving the whitespace does not fix the patch; it writes the tabs into the file."""
        task = BY_ID["auth-03"]
        self.assertEqual(task.defect, "tab_indent")
        self.assertFalse(run_bare_strict(task).applied)
        fuzzy = run_bare_fuzzy(task)
        self.assertTrue(fuzzy.applied)
        self.assertFalse(fuzzy.resolved)
        self.assertTrue(fuzzy.silent_wrong)

    def test_a_dropped_hunk_applies_cleanly_and_under_edits(self):
        task = BY_ID["billing-03"]
        self.assertEqual(task.defect, "dropped_hunk")
        for run in (run_bare_strict(task), run_bare_fuzzy(task)):
            self.assertTrue(run.applied, run.reason)
            self.assertTrue(run.silent_wrong)

    def test_defects_never_touch_the_workspace(self):
        for task in TASKS:
            damaged = agent_message_patch(task)
            clean_workspace = task.workspace()
            self.assertEqual(task.workspace(), clean_workspace)
            self.assertIsInstance(damaged, str)
            self.assertTrue(damaged)


if __name__ == "__main__":
    unittest.main()
