"""Which of the lines a commit added did later commits delete? The one place this is worked out.

A line that a later commit moves to another file (a rename, a split file, a moved block) is not deleted: it
is followed to the new file and watched there. Git records no moves, so a move is recognised from the diff:
in one commit, the two files share at least MOVE_LINES lines of MOVE_CHARS or more characters that were
deleted from one and added to the other. The threshold is there so that a common line such as `return nil`,
deleted in one file and added in another by chance, does not count as moved.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator

MOVE_LINES = 5
MOVE_CHARS = 20


class Moves:
    """For later commits: the file a deleted line was moved to. Remembers what it worked out, so share one
    between the commits of a repo."""

    def __init__(self) -> None:
        self._added_in: dict[str, dict[str, list[str]]] = {}
        self._targets: dict[tuple[str, str], set[str]] = {}

    def _where_added(self, commit) -> dict[str, list[str]]:
        got = self._added_in.get(commit.sha)
        if got is None:
            got = self._added_in[commit.sha] = {}
            for path in sorted(commit.added):
                for line in commit.added[path]:
                    got.setdefault(line, []).append(path)
        return got

    def target(self, commit, path: str, line: str) -> str | None:
        """The file `commit` moved `line` to when it deleted it from `path`, or None if it did not move it."""
        where = self._where_added(commit)
        if line not in where:
            return None
        key = (commit.sha, path)
        if key not in self._targets:
            shared = Counter(to for gone in commit.removed.get(path, ()) if len(gone) >= MOVE_CHARS
                             for to in where.get(gone, ()) if to != path)
            self._targets[key] = {to for to, n in shared.items() if n >= MOVE_LINES}
        return next((to for to in where[line] if to in self._targets[key]), None)


def deletions(added: dict[str, set[str]], ts: float, later: Iterable, within: float, moves: Moves | None = None) -> Iterator[tuple]:
    """(later commit, file the line was first added to, line) for each line of `added` (file -> lines) that a
    commit in `later` made after `ts` and at most `within` seconds after it deleted. Each line comes once, at
    its first deletion."""
    moves = moves or Moves()
    at: dict[str, dict[str, set[str]]] = {p: {line: {p} for line in lines} for p, lines in added.items() if lines}
    for c in sorted((c for c in later if ts < c.ts <= ts + within), key=lambda c: c.ts):
        landed = []
        for path in [p for p in at if p in c.removed]:
            for line in at[path].keys() & c.removed[path]:
                origins = at[path].pop(line)
                to = moves.target(c, path, line)
                if to is None:
                    for origin in origins:
                        yield c, origin, line
                else:
                    landed.append((to, line, origins))
        for to, line, origins in landed:  # after the loop: what this commit moved in, it did not also delete there
            at.setdefault(to, {}).setdefault(line, set()).update(origins)
