"""Three ways to get an agent's work into a score.

All three receive the same task and the same agent workspace. They differ only in where
the patch comes from and how forgiving the applier is.

* ``bare-strict``   read the diff the agent typed, apply it exactly, all hunks or none.
* ``bare-fuzzy``    read the same diff, search for each hunk, apply the ones that place.
* ``workspace``     ignore what the agent typed; diff the workspace against the base.

``workspace`` is the paper's full adapter reduced to its load-bearing part: candidate
patches are collected from repository state rather than parsed from the agent's final
message.
"""

import time
from typing import Callable, Dict, List, NamedTuple

from data.tasks import Task
from src import patch as patchlib
from src.defects import inject


class RunResult(NamedTuple):
    task_id: str
    adapter: str
    defect: str
    intent_correct: bool
    applied: bool  # the patch was accepted without a reported error
    partial: bool  # some hunks landed and others did not
    resolved: bool  # the resulting tree is the tree the task required
    silent_wrong: bool  # accepted without error, and still not the required tree
    reason: str
    extract_ms: float
    patch_bytes: int


def agent_message_patch(task: Task) -> str:
    """The diff the agent wrote into its final message, defects included.

    Generated from the agent's real workspace edits and then damaged, so the intent it
    describes is always the intent the agent had. Only the description is unreliable.
    """
    return inject(task.defect, patchlib.generate(task.base(), task.workspace()))


def workspace_patch(task: Task) -> str:
    """The diff the runner exports from repository state."""
    base, work = task.base(), task.workspace()
    return patchlib.clean(patchlib.generate(base, work))


def _score(task: Task, adapter: str, patch_text: str, result: patchlib.ApplyResult,
           extract_ms: float) -> RunResult:
    resolved = result.tree == task.gold()
    accepted = result.ok
    return RunResult(
        task_id=task.id,
        adapter=adapter,
        defect=task.defect,
        intent_correct=task.intent_correct,
        applied=accepted,
        partial=result.partial,
        resolved=resolved,
        silent_wrong=accepted and not resolved and task.intent_correct,
        reason="" if resolved else (result.reason or "applied, wrong result"),
        extract_ms=extract_ms,
        patch_bytes=len(patch_text),
    )


def run_bare_strict(task: Task) -> RunResult:
    start = time.perf_counter()
    text = agent_message_patch(task)
    result = patchlib.apply_strict(text, task.base())
    elapsed = (time.perf_counter() - start) * 1000.0
    return _score(task, "bare-strict", text, result, elapsed)


def run_bare_fuzzy(task: Task) -> RunResult:
    start = time.perf_counter()
    text = agent_message_patch(task)
    result = patchlib.apply_lenient(text, task.base())
    elapsed = (time.perf_counter() - start) * 1000.0
    return _score(task, "bare-fuzzy", text, result, elapsed)


def run_workspace(task: Task) -> RunResult:
    start = time.perf_counter()
    text = workspace_patch(task)
    result = patchlib.apply_strict(text, task.base())
    elapsed = (time.perf_counter() - start) * 1000.0
    return _score(task, "workspace", text, result, elapsed)


ADAPTERS: Dict[str, Callable[[Task], RunResult]] = {
    "bare-strict": run_bare_strict,
    "bare-fuzzy": run_bare_fuzzy,
    "workspace": run_workspace,
}

ORDER: List[str] = ["bare-strict", "bare-fuzzy", "workspace"]
