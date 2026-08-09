"""Realistic ways an agent's hand-written unified diff differs from a correct one.

Each injector takes a diff that is known good and damages it the way a language model
damages one: the edit it intended is still recognisable, but the text it typed is not a
faithful description of the change.

The classes split into three groups, and the split is the point:

* **loud** — the patch is rejected, so the run fails visibly (`line_drift`, `tab_indent`,
  `stale_context`, `wrong_path_root`);
* **quiet** — the patch applies and produces the wrong file (`truncated_hunk`,
  `dropped_hunk`);
* **harmless** — the applier absorbs it (`crlf`, `prose_wrapper`).

No injector touches the workspace. The agent's actual edits are identical in every arm.
"""

import re
from typing import Callable, Dict, List

LINE_DRIFT = 7

HUNK_HEADER = re.compile(r"^@@ -(\d+)(,\d+)? \+(\d+)(,\d+)? @@(.*)$")
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")


def none(patch: str) -> str:
    return patch


def line_drift(patch: str) -> str:
    """Hunk headers claim line numbers the file does not have.

    The commonest defect in a model-authored diff: the edit is right, the arithmetic that
    located it is not.
    """
    out: List[str] = []
    for line in patch.split("\n"):
        match = HUNK_HEADER.match(line)
        if match:
            old = int(match.group(1)) + LINE_DRIFT
            new = int(match.group(3)) + LINE_DRIFT
            out.append(
                "@@ -%d%s +%d%s @@%s"
                % (old, match.group(2) or "", new, match.group(4) or "", match.group(5))
            )
        else:
            out.append(line)
    return "\n".join(out)


def tab_indent(patch: str) -> str:
    """Context re-indented with tabs. The change is right; the bytes are not."""
    out: List[str] = []
    for line in patch.split("\n"):
        if line[:1] in (" ", "-", "+") and not line.startswith(("---", "+++")):
            marker, body = line[:1], line[1:]
            out.append(marker + re.sub(r"^(    )+", lambda m: "\t" * (len(m.group(0)) // 4), body))
        else:
            out.append(line)
    return "\n".join(out)


def crlf(patch: str) -> str:
    """Windows line endings on the patch text itself."""
    return patch.replace("\n", "\r\n")


def stale_context(patch: str) -> str:
    """One context line describes a version of the file that no longer exists.

    This is what a stale read produces: the agent looked at the file, something changed,
    and the diff still quotes what it saw.
    """
    out: List[str] = []
    damaged = False
    for line in patch.split("\n"):
        if not damaged and line.startswith(" ") and IDENTIFIER.search(line):
            out.append(IDENTIFIER.sub(lambda m: m.group(0) + "_v2", line, count=1))
            damaged = True
        else:
            out.append(line)
    return "\n".join(out)


def wrong_path_root(patch: str) -> str:
    """The agent prefixes the repository name it saw in the prompt."""
    return re.sub(r"^(\+\+\+ b/|--- a/)", r"\1repo/", patch, flags=re.MULTILINE)


def truncated_hunk(patch: str) -> str:
    """The last added line is missing, and the header count is adjusted to match.

    Long generations get cut short. The resulting patch is well formed, applies without
    complaint, and writes a version of the change that is one line short of the one the
    agent made in its workspace.
    """
    lines = patch.split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith("+") and not lines[index].startswith("+++"):
            del lines[index]
            break
    else:
        return "\n".join(lines) + "\n"
    for index in range(len(lines) - 1, -1, -1):
        match = HUNK_HEADER.match(lines[index])
        if match:
            new_count = int((match.group(4) or ",1")[1:]) - 1
            lines[index] = "@@ -%s%s +%s,%d @@%s" % (
                match.group(1), match.group(2) or "", match.group(3), new_count, match.group(5)
            )
            break
    return "\n".join(lines) + "\n"


def dropped_hunk(patch: str) -> str:
    """A two-part change written up as one part.

    The agent made both edits in the workspace and described only the first. Everything
    about the resulting patch is well formed.
    """
    lines = patch.split("\n")
    starts = [index for index, line in enumerate(lines) if line.startswith("@@ ")]
    if len(starts) < 2:
        return truncated_hunk(patch)
    return "\n".join(lines[: starts[-1]]).rstrip("\n") + "\n"


def prose_wrapper(patch: str) -> str:
    """The diff arrives inside a fenced block with an explanation around it."""
    return (
        "Here is the patch that fixes the issue:\n\n```diff\n"
        + patch.rstrip("\n")
        + "\n```\n\nLet me know if you would like me to run the tests.\n"
    )


INJECTORS: Dict[str, Callable[[str], str]] = {
    "none": none,
    "line_drift": line_drift,
    "tab_indent": tab_indent,
    "crlf": crlf,
    "stale_context": stale_context,
    "wrong_path_root": wrong_path_root,
    "truncated_hunk": truncated_hunk,
    "dropped_hunk": dropped_hunk,
    "prose_wrapper": prose_wrapper,
}

# Documented before the corpus was scored. Used only for reporting, never by the appliers.
EXPECTED_GROUP: Dict[str, str] = {
    "none": "harmless",
    "crlf": "harmless",
    "prose_wrapper": "harmless",
    "line_drift": "loud",
    "tab_indent": "loud",
    "stale_context": "loud",
    "wrong_path_root": "loud",
    "truncated_hunk": "quiet",
    "dropped_hunk": "quiet",
}


def inject(name: str, patch: str) -> str:
    if name not in INJECTORS:
        raise KeyError("unknown defect: %s" % name)
    return INJECTORS[name](patch)
