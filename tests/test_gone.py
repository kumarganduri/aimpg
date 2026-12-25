"""Lines a later commit moves to another file are followed there, not counted as deleted."""

from gitrepo import DAY, Repo, days_ago

from aimpg import durable, gitkept, labels, where

CLAUDE = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"
BODY = "".join(f"value_{i} = compute_something_long({i})\n" for i in range(10))


def start(path) -> Repo:
    r = Repo(path)
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(200))
    r.commit({"old/a.py": BODY}, f"feat: a{CLAUDE}", days_ago(100))
    return r


def gone30(r: Repo) -> float:
    rows = labels.analyze(str(r.path), days_ago(150), days_ago(0))["rows"]
    return next(row["gone30"] for row in rows if row["tool"] == "claude")


def move(r: Repo, old: str, new: str, when: float, text: str | None = None) -> None:
    r.git("rm", "-q", old)
    r.commit({new: text if text is not None else BODY}, f"move {old}", when)


def test_a_renamed_file_is_not_rework(tmp_path):
    r = start(tmp_path / "repo")
    move(r, "old/a.py", "new/b.py", days_ago(95))
    assert gone30(r) == 0
    s = where.summarize(str(r.path))
    assert s["labelled"]["reworked"] == 0 and s["worst"] == []


def test_a_moved_line_is_still_watched_in_its_new_file(tmp_path):
    r = start(tmp_path / "repo")
    move(r, "old/a.py", "new/b.py", days_ago(95))
    move(r, "new/b.py", "newer/c.py", days_ago(93))
    r.remove("newer/c.py", "drop it", days_ago(90))
    assert gone30(r) == 1
    worst = where.summarize(str(r.path))["worst"][0]
    assert worst["deleted_by_subject"] == "drop it" and worst["folder"] == "old/"  # counted where the commit put it


def test_lines_deleted_during_the_move_still_count(tmp_path):
    r = start(tmp_path / "repo")
    move(r, "old/a.py", "new/b.py", days_ago(95), "".join(BODY.splitlines(keepends=True)[:6]))
    assert gone30(r) == 0.4


def test_a_few_shared_lines_are_chance_not_a_move(tmp_path):
    r = start(tmp_path / "repo")
    move(r, "old/a.py", "new/b.py", days_ago(95), "".join(BODY.splitlines(keepends=True)[:4]))
    assert gone30(r) == 1


def test_a_deletion_after_the_window_does_not_count(tmp_path):
    r = start(tmp_path / "repo")
    move(r, "old/a.py", "new/b.py", days_ago(95))
    r.remove("new/b.py", "drop it late", days_ago(60))
    assert gone30(r) == 0


def test_working_change_uses_the_same_rule_whatever_the_order_of_the_commits(tmp_path):
    r = start(tmp_path / "repo")
    move(r, "old/a.py", "new/b.py", days_ago(95))
    commits = gitkept.load_commits(str(r.path), days_ago(300), reflog=False)
    first = next(c for c in commits if c.subject.startswith("feat: a"))
    assert not durable._reworked(first, commits)
    r.remove("new/b.py", "drop it", days_ago(90))
    commits = gitkept.load_commits(str(r.path), days_ago(300), reflog=False)
    assert durable._reworked(first, commits) and durable._reworked(first, commits[::-1])
    assert durable.MATURE_AFTER == 30 * DAY
