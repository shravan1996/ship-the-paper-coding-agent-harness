"""Unified diff: generate, parse, and apply.

Two appliers, because the difference between them is the whole experiment.

`apply_strict` is what a naive in-house patch step does: every context and removed line
must match at the line number the hunk header claims, and if any hunk fails the file is
left untouched.

`apply_lenient` is what a harness author writes after watching strict mode reject a lot of
nearly-correct diffs: search a window around the stated offset, compare context with
whitespace collapsed, and apply the hunks that do place. It rescues real patches. It also
applies some of them halfway.

Files are handled as lists of lines without endings. Every fixture ends with a newline, so
the round trip is exact and line-ending damage in the *patch text* stays where it belongs:
in the patch, not in the tree.
"""

import difflib
import re
from typing import Dict, List, NamedTuple, Optional, Tuple

from .repo import Tree, clone

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
CONTEXT_RADIUS = 3
# How far either side of the stated line number the lenient applier will look. Three lines
# of context means a hunk displaced by more than this has no unambiguous home anyway.
SEARCH_WINDOW = 40


class Hunk(NamedTuple):
    old_start: int  # 1-based, as written in the header
    lines: List[str]  # each begins with ' ', '-' or '+'


class FilePatch(NamedTuple):
    path: str
    hunks: List[Hunk]


class ApplyResult(NamedTuple):
    tree: Tree
    ok: bool
    partial: bool  # some hunks landed and others did not: the tree is now half-edited
    reason: str


def _to_lines(text: str) -> List[str]:
    parts = text.split("\n")
    return parts[:-1] if parts and parts[-1] == "" else parts


def _from_lines(lines: List[str]) -> str:
    return "".join(line + "\n" for line in lines)


def generate(base: Tree, work: Tree, paths: Optional[List[str]] = None) -> str:
    """Render the difference between two trees as a unified diff.

    This is the full adapter's patch collection: read the workspace, diff it against the
    base commit, emit the result. No agent text is involved, so no agent text can be wrong.
    """
    if paths is None:
        paths = sorted(set(base) | set(work))
    chunks: List[str] = []
    for path in paths:
        before, after = base.get(path, ""), work.get(path, "")
        if before == after:
            continue
        diff = difflib.unified_diff(
            [line + "\n" for line in _to_lines(before)],
            [line + "\n" for line in _to_lines(after)],
            fromfile="a/%s" % path,
            tofile="b/%s" % path,
            n=CONTEXT_RADIUS,
        )
        chunks.append("".join(line if line.endswith("\n") else line + "\n" for line in diff))
    return "".join(chunks)


def clean(patch_text: str) -> str:
    """Normalise a patch before applying it.

    The full adapter runs this over its own output. It is cheap, and it is the only
    normalisation either adapter does: CRLF to LF, and a guaranteed final newline.
    """
    if not patch_text:
        return patch_text
    text = patch_text.replace("\r\n", "\n")
    return text if text.endswith("\n") else text + "\n"


def _declared(match: "re.Match") -> Tuple[int, int]:
    old = int(match.group(2)) if match.group(2) is not None else 1
    new = int(match.group(4)) if match.group(4) is not None else 1
    return old, new


def parse(patch_text: str) -> List[FilePatch]:
    """Parse unified diff text into file patches.

    Hunk bodies are bounded by the counts in the hunk header, which is what lets the
    parser ignore a fenced block, a closing fence, and the sentence the agent wrote after
    it. A hunk whose body is shorter than its header claims simply ends early.
    """
    raw_lines = patch_text.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    lines = [line[:-1] if line.endswith("\r") else line for line in raw_lines]

    files: List[FilePatch] = []
    current_path: Optional[str] = None
    hunks: List[Hunk] = []
    index = 0

    def flush() -> None:
        if current_path is not None:
            files.append(FilePatch(current_path, list(hunks)))

    while index < len(lines):
        line = lines[index]

        if line.startswith("--- "):
            flush()
            current_path, hunks = None, []
            index += 1
            continue

        if line.startswith("+++ "):
            target = line[4:].strip()
            if target.startswith("b/"):
                target = target[2:]
            current_path = target
            index += 1
            continue

        match = HUNK_HEADER.match(line)
        if not match:
            index += 1
            continue
        if current_path is None:
            raise ValueError("hunk header before any file header")

        old_left, new_left = _declared(match)
        body: List[str] = []
        index += 1
        while index < len(lines) and (old_left > 0 or new_left > 0):
            candidate = lines[index]
            if HUNK_HEADER.match(candidate) or candidate.startswith(("--- ", "+++ ")):
                break
            marker = candidate[:1]
            if candidate == "":
                marker, candidate = " ", " "  # a blank context line written without its space
            if marker == " ":
                if old_left == 0 or new_left == 0:
                    break
                old_left -= 1
                new_left -= 1
            elif marker == "-":
                if old_left == 0:
                    break
                old_left -= 1
            elif marker == "+":
                if new_left == 0:
                    break
                new_left -= 1
            else:
                break  # prose, a fence, or anything else that is not hunk body
            body.append(candidate)
            index += 1
        hunks.append(Hunk(old_start=int(match.group(1)), lines=body))

    flush()

    if not files:
        raise ValueError("no file headers found in patch text")
    if not any(fp.hunks for fp in files):
        raise ValueError("patch contains no hunks")
    return files


def _old_lines(hunk: Hunk) -> List[str]:
    return [line[1:] for line in hunk.lines if line[:1] in (" ", "-")]


def _new_lines(hunk: Hunk) -> List[str]:
    return [line[1:] for line in hunk.lines if line[:1] in (" ", "+")]


def _matches_at(source: List[str], index: int, expected: List[str], fuzzy: bool) -> bool:
    if index < 0 or index + len(expected) > len(source):
        return False
    for offset, want in enumerate(expected):
        got = source[index + offset]
        if fuzzy:
            if " ".join(got.split()) != " ".join(want.split()):
                return False
        elif got != want:
            return False
    return True


def _place(source: List[str], hunk: Hunk, fuzzy: bool, window: int) -> Optional[int]:
    expected = _old_lines(hunk)
    if not expected:
        return None
    stated = hunk.old_start - 1
    if _matches_at(source, stated, expected, fuzzy):
        return stated
    for delta in range(1, window + 1):
        for candidate in (stated - delta, stated + delta):
            if _matches_at(source, candidate, expected, fuzzy):
                return candidate
    return None


def _apply(patch_text: str, base: Tree, fuzzy: bool, window: int,
           all_or_nothing: bool) -> ApplyResult:
    try:
        files = parse(patch_text)
    except ValueError as exc:
        return ApplyResult(clone(base), False, False, "malformed patch: %s" % exc)

    out = clone(base)
    landed = 0
    failed = 0
    reason = ""

    for file_patch in files:
        if file_patch.path not in base:
            failed += max(len(file_patch.hunks), 1)
            reason = reason or "unknown path %s" % file_patch.path
            continue

        source = _to_lines(base[file_patch.path])
        placements: List[Tuple[int, Hunk]] = []
        for hunk in file_patch.hunks:
            index = _place(source, hunk, fuzzy, window)
            if index is None:
                failed += 1
                reason = reason or "hunk at line %d did not match" % hunk.old_start
            else:
                placements.append((index, hunk))
                landed += 1

        if not placements:
            continue
        # Apply from the bottom so an earlier hunk's length change cannot move a later one.
        for index, hunk in sorted(placements, key=lambda pair: -pair[0]):
            source[index:index + len(_old_lines(hunk))] = _new_lines(hunk)
        out[file_patch.path] = _from_lines(source)

    if failed and all_or_nothing:
        return ApplyResult(clone(base), False, False, reason)
    if failed and landed:
        return ApplyResult(out, False, True, reason)
    if failed:
        return ApplyResult(out, False, False, reason)
    return ApplyResult(out, True, False, "")


def apply_strict(patch_text: str, base: Tree) -> ApplyResult:
    """Exact context at the stated line number, all hunks or none."""
    return _apply(patch_text, base, fuzzy=False, window=0, all_or_nothing=True)


def apply_lenient(patch_text: str, base: Tree) -> ApplyResult:
    """Whitespace-insensitive context, searched around the stated offset, hunk by hunk."""
    return _apply(patch_text, base, fuzzy=True, window=SEARCH_WINDOW, all_or_nothing=False)


def hunk_count(patch_text: str) -> int:
    try:
        return sum(len(fp.hunks) for fp in parse(patch_text))
    except ValueError:
        return 0


def stats(patch_text: str) -> Dict[str, int]:
    return {"bytes": len(patch_text), "hunks": hunk_count(patch_text)}
