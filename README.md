# ship-the-paper-coding-agent-harness

A small, dependency-free test of one idea from **[Claw-SWE-Bench: A Benchmark for Evaluating OpenClaw-style Agent Harnesses on Coding Tasks](https://arxiv.org/abs/2606.12344)** (Mengyu Zheng et al., arXiv:2606.12344, 10 June 2026).

Companion prototype for the *Ship the Paper* article **"The harness decides what a coding agent looks capable of. The prompt layer does not."**

## The research question

Claw-SWE-Bench holds the model, prompt, runtime budget and evaluator fixed and varies only the **adapter**: the layer that prepares the workspace, dispatches the task, and collects the candidate patch. Its Table 1 reports that OpenClaw on GLM 5.1 scores **19.1% Pass@1** with a bare adapter that asks the agent to print a unified diff in its final message, and **73.4%** with a full adapter that exports the patch from repository state. Apply failures fall from 69.1% to under 1.5%. Same model, same tasks, 54.3 points.

The paper measures the outcome. It does not decompose it. This prototype does:

> **When patch collection changes, how much of the shift is the harness recovering work the agent already did, and how much is it doing work the agent did not do?**

The distinction matters because only one of those two things is a capability claim.

## How the agent is held fixed

Every task carries the agent's **workspace edits** — the change it actually made to the files. Those edits are byte-identical in all three arms. What varies is the route from the workspace to a score:

| Arm | Where the patch comes from | How it is applied |
| --- | --- | --- |
| `bare-strict` | The unified diff the agent typed into its final message | Exact context at the stated line number, all hunks or none |
| `bare-fuzzy` | The same message text | Context searched around the offset, whitespace collapsed, hunk by hunk |
| `workspace` | Diffed from repository state, agent text ignored | Exact, all hunks or none |

`bare-strict` is a naive in-house patch step. `bare-fuzzy` is closer to what `git apply` and `patch(1)` actually do, so it is the more conservative comparison. `workspace` is the paper's full adapter reduced to its load-bearing part.

Six of the thirty tasks (20%) carry a **wrong intent**: the agent did competent-looking work on the wrong thing. No adapter can rescue those, and that is the point of including them.

The diff the agent types is generated from its real edits and then damaged by one of nine injectors — drifted hunk headers, tab re-indentation, stale context, a wrong path root, CRLF, a fenced block with prose around it, a dropped hunk, a truncated hunk, or nothing at all. The injectors never touch the workspace.

## Results

30 tasks, 6 synthetic repositories, Python 3.9.6 on an arm64 Mac. No network, no model, no GPU.

| Arm | Resolved | Rejected | Partially applied | Applied but wrong | Median ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| `bare-strict` | 30.0% | 40.0% | 0.0% | 16.7% | 0.046 |
| `bare-fuzzy` | 43.3% | 20.0% | 3.3% | 23.3% | 0.046 |
| `workspace` | **80.0%** | 0.0% | 0.0% | **0.0%** | 0.042 |

The agent got 24 of 30 tasks right in its workspace, so **80.0% is the ceiling**. The three adapters recover 37.5%, 54.2% and 100.0% of it respectively. The workspace adapter reaches the ceiling exactly and never exceeds it: it recovers all of the agent's competence and adds none.

By defect class, over correct-intent tasks only. This table does not depend on how often each defect occurs:

| Defect | `bare-strict` | `bare-fuzzy` | `workspace` |
| --- | --- | --- | --- |
| `none` | pass 6/6 | pass 6/6 | pass 6/6 |
| `crlf` | pass 1/1 | pass 1/1 | pass 1/1 |
| `prose_wrapper` | pass 2/2 | pass 2/2 | pass 2/2 |
| `line_drift` | reject 4/4 | pass 4/4 | pass 4/4 |
| `stale_context` | reject 3/3 | reject 3/3 | pass 3/3 |
| `wrong_path_root` | reject 1/1 | reject 1/1 | pass 1/1 |
| `tab_indent` | reject 2/2 | **silent 2/2** | pass 2/2 |
| `dropped_hunk` | **silent 3/3** | **silent 3/3** | pass 3/3 |
| `truncated_hunk` | **silent 2/2** | **silent 2/2** | pass 2/2 |

"silent" means the patch applied without an error and produced a file the agent did not write.

Making the applier more forgiving raised the resolved rate by 13.3 points and raised the silent-wrong rate by 6.7 points as well: `tab_indent` moved from a rejection to a wrong file, and one task in two hunks was left half-edited. The forgiving fix buys resolved tasks by converting some loud failures into quiet ones.

### Sensitivity to how often the agent's diff is defective

Derived from the measured clean and defective rates, scaled by the corpus intent-correct share:

| Arm | 0% | 25% | 50% | 73% (this corpus) | 100% |
| --- | ---: | ---: | ---: | ---: | ---: |
| `bare-strict` | 80.0% | 63.3% | 46.7% | 31.1% | 13.3% |
| `bare-fuzzy` | 80.0% | 67.8% | 55.6% | 44.2% | 31.1% |
| `workspace` | 80.0% | 80.0% | 80.0% | 80.0% | 80.0% |

The workspace line is flat by construction, and that is the finding. The bare arms' scores are a function of a variable that has nothing to do with software engineering ability.

## Run it

```bash
git clone https://github.com/shravan1996/ship-the-paper-coding-agent-harness
cd ship-the-paper-coding-agent-harness
PYTHONPATH=. python3 -m unittest discover -s tests   # 24 tests
PYTHONPATH=. python3 eval.py                          # writes results.json
```

Python 3.9+. No third-party packages.

## What this does not show

* It does not reproduce Claw-SWE-Bench. There is no model, no container, no real repository, and no test suite: "resolved" means the resulting tree equals the tree the task required.
* The defect mix is a design parameter, not a measurement. The rate-independent result is the per-defect table; the corpus-level rates should be read alongside the sensitivity curve.
* The nine defect classes were chosen by the same person who wrote the appliers, which is the most likely source of optimism in every number here.
* Real `git apply` is more capable than `bare-strict` and differs from `bare-fuzzy` in its details. The two bare arms bracket a real tool rather than emulate one.

## Layout

```
src/repo.py       in-memory trees and workspace edits
src/patch.py      unified diff generate, parse, apply (strict and lenient)
src/defects.py    nine ways an agent-authored diff goes wrong
src/adapters.py   the three arms
data/repos.py     six synthetic repositories
data/tasks.py     thirty tasks, six with a wrong intent
eval.py           scores every arm and writes results.json
```

MIT.
