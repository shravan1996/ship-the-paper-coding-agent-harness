"""An in-memory repository tree.

Small enough to hold the whole corpus in memory, which is what makes the two adapters
comparable: both start from a byte-identical base tree, and the only thing that differs
is how the agent's work gets from the workspace back into a patch.
"""

from typing import Dict, Iterable, List, Tuple

# path -> file contents. Kept as text, not bytes: line endings are part of what we test,
# so they stay inside the string rather than being normalised at the boundary.
Tree = Dict[str, str]


def clone(tree: Tree) -> Tree:
    """A defensive copy. Every arm mutates its own tree and no other."""
    return dict(tree)


def split_lines(text: str) -> List[str]:
    """Split keeping line endings, so a missing final newline survives a round trip."""
    return text.splitlines(keepends=True)


def join_lines(lines: Iterable[str]) -> str:
    return "".join(lines)


def apply_edits(tree: Tree, edits: Iterable[Tuple[str, str, str]]) -> Tree:
    """Apply (path, find, replace) edits directly to a copy of the tree.

    This stands in for the agent editing files in its workspace with whatever tool the
    harness gives it. It is deliberately not a patch: the workspace edit is the ground
    truth that both adapters are trying to recover.
    """
    out = clone(tree)
    for path, find, replace in edits:
        if path not in out:
            raise KeyError("edit targets a file that is not in the tree: %s" % path)
        if out[path].count(find) != 1:
            raise ValueError(
                "edit anchor is not unique in %s (%d matches)" % (path, out[path].count(find))
            )
        out[path] = out[path].replace(find, replace, 1)
    return out


def changed_paths(base: Tree, work: Tree) -> List[str]:
    return sorted(path for path in base if base[path] != work.get(path, base[path]))
