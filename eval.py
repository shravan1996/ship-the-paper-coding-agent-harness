"""Score the corpus under all three adapters and print the report.

    PYTHONPATH=. python3 eval.py

Writes results.json beside this file. No network, no model, no third-party package.
"""

import json
import os
import platform
import statistics
import sys
from typing import Dict, List

from data.tasks import DEFECT_MIX, TASKS
from src.adapters import ADAPTERS, ORDER, RunResult
from src.defects import EXPECTED_GROUP

CONTINUE_THRESHOLD = 25.0  # percentage points of resolved rate, workspace over bare-strict
STOP_THRESHOLD = 10.0


def run_all() -> Dict[str, List[RunResult]]:
    return {name: [ADAPTERS[name](task) for task in TASKS] for name in ORDER}


def pct(count: int, total: int) -> float:
    return 100.0 * count / total if total else 0.0


def summarise(runs: List[RunResult]) -> Dict[str, float]:
    total = len(runs)
    correct = [run for run in runs if run.intent_correct]
    return {
        "tasks": total,
        "resolved_pct": pct(sum(1 for r in runs if r.resolved), total),
        "apply_failed_pct": pct(sum(1 for r in runs if not r.applied), total),
        "partial_pct": pct(sum(1 for r in runs if r.partial), total),
        "silent_wrong_pct": pct(sum(1 for r in runs if r.silent_wrong), total),
        "resolved_of_correct_intent_pct": pct(
            sum(1 for r in correct if r.resolved), len(correct)
        ),
        "median_ms": statistics.median(r.extract_ms for r in runs),
        "mean_patch_bytes": statistics.mean(r.patch_bytes for r in runs),
    }


def defect_matrix(results: Dict[str, List[RunResult]]) -> Dict[str, Dict[str, str]]:
    """Outcome per defect class, over correct-intent tasks only.

    This is the rate-independent result: it does not depend on how often each defect
    occurs, only on whether an adapter survives it.
    """
    matrix: Dict[str, Dict[str, str]] = {}
    for defect in sorted(DEFECT_MIX):
        row: Dict[str, str] = {}
        for name in ORDER:
            runs = [
                r for r in results[name] if r.defect == defect and r.intent_correct
            ]
            if not runs:
                row[name] = "n/a"
                continue
            resolved = sum(1 for r in runs if r.resolved)
            if resolved == len(runs):
                row[name] = "pass %d/%d" % (resolved, len(runs))
            elif any(r.silent_wrong for r in runs):
                row[name] = "silent %d/%d" % (sum(1 for r in runs if r.silent_wrong), len(runs))
            else:
                row[name] = "reject %d/%d" % (len(runs) - resolved, len(runs))
        matrix[defect] = row
    return matrix


def sensitivity(results: Dict[str, List[RunResult]]) -> Dict[str, Dict[str, float]]:
    """Resolved rate as a function of how often the agent's diff is defective.

    Derived, not measured: it recombines the measured clean and defective rates at other
    mixes. Both rates are taken over correct-intent tasks only and then scaled by the
    corpus intent-correct share, so the curve moves with diff quality alone.
    """
    share = sum(1 for task in TASKS if task.intent_correct) / len(TASKS)
    out: Dict[str, Dict[str, float]] = {}
    for name in ORDER:
        correct = [r for r in results[name] if r.intent_correct]
        clean = [r for r in correct if r.defect == "none"]
        dirty = [r for r in correct if r.defect != "none"]
        clean_rate = pct(sum(1 for r in clean if r.resolved), len(clean))
        dirty_rate = pct(sum(1 for r in dirty if r.resolved), len(dirty))
        out[name] = {
            "%d%%" % int(round(p * 100)): round(share * ((1 - p) * clean_rate + p * dirty_rate), 1)
            for p in (0.0, 0.25, 0.5, 0.733, 1.0)
        }
    return out


def main() -> int:
    results = run_all()
    summaries = {name: summarise(results[name]) for name in ORDER}

    print("Corpus: %d tasks, %d repositories, %d with a wrong intent (%.0f%%)" % (
        len(TASKS),
        len({task.repo for task in TASKS}),
        sum(1 for task in TASKS if not task.intent_correct),
        pct(sum(1 for task in TASKS if not task.intent_correct), len(TASKS)),
    ))
    print("Environment: Python %s, %s %s\n" % (
        platform.python_version(), platform.system(), platform.machine()
    ))

    header = "%-13s %9s %9s %9s %9s %9s" % (
        "adapter", "resolved", "rejected", "partial", "silent", "ms")
    print(header)
    print("-" * len(header))
    for name in ORDER:
        s = summaries[name]
        print("%-13s %8.1f%% %8.1f%% %8.1f%% %8.1f%% %9.3f" % (
            name,
            s["resolved_pct"],
            s["apply_failed_pct"],
            s["partial_pct"],
            s["silent_wrong_pct"],
            s["median_ms"],
        ))

    print("\nBy defect class, correct-intent tasks only")
    matrix = defect_matrix(results)
    print("%-16s %-14s %-14s %-14s %s" % ("defect", "bare-strict", "bare-fuzzy", "workspace", "group"))
    for defect, row in matrix.items():
        print("%-16s %-14s %-14s %-14s %s" % (
            defect, row["bare-strict"], row["bare-fuzzy"], row["workspace"],
            EXPECTED_GROUP[defect],
        ))

    print("\nResolved rate if the agent's diff is defective p%% of the time (derived)")
    sens = sensitivity(results)
    keys = list(sens[ORDER[0]].keys())
    print("%-13s %s" % ("adapter", " ".join("%7s" % k for k in keys)))
    for name in ORDER:
        print("%-13s %s" % (name, " ".join("%6.1f%%" % sens[name][k] for k in keys)))

    gap = summaries["workspace"]["resolved_pct"] - summaries["bare-strict"]["resolved_pct"]
    ceiling = pct(sum(1 for task in TASKS if task.intent_correct), len(TASKS))
    print("\nWorkspace over bare-strict: %+.1f points" % gap)
    print("Workspace over bare-fuzzy:  %+.1f points" % (
        summaries["workspace"]["resolved_pct"] - summaries["bare-fuzzy"]["resolved_pct"]))
    print("Competence ceiling: %.1f%% (the share of tasks the agent got right)" % ceiling)
    for name in ORDER:
        print("  %-13s recovers %5.1f%% of it" % (
            name, 100.0 * summaries[name]["resolved_pct"] / ceiling))
    if gap >= CONTINUE_THRESHOLD:
        print("CONTINUE threshold met (>= %.0f points)." % CONTINUE_THRESHOLD)
    elif gap < STOP_THRESHOLD:
        print("STOP threshold hit (< %.0f points)." % STOP_THRESHOLD)
    else:
        print("Between thresholds: inconclusive.")

    payload = {
        "corpus": {
            "tasks": len(TASKS),
            "repositories": sorted({task.repo for task in TASKS}),
            "wrong_intent": sum(1 for task in TASKS if not task.intent_correct),
            "defect_mix": DEFECT_MIX,
        },
        "environment": {
            "python": platform.python_version(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "summary": summaries,
        "defect_matrix": matrix,
        "sensitivity": sens,
        "runs": [run._asdict() for name in ORDER for run in results[name]],
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.json")
    with open(out_path, "w") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
    print("\nWrote %s" % out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
