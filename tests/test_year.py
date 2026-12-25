"""`aimpg year`: a year of commits, how much was AI-labelled and how much is still there."""

import json
import os
from datetime import datetime

import pytest
from gitrepo import Repo

from aimpg import card, ledger, year
from aimpg.cli import main

CLAUDE = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"
CURSOR = "\n\nCo-authored-by: Cursor <cursoragent@cursor.com>"
NOW = datetime(2025, 12, 25, 12).timestamp()


@pytest.fixture(autouse=True)
def _own_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER", tmp_path / "ledger.json")


def at(month: int, day: int, hour: int = 12, y: int = 2025) -> float:
    return datetime(y, month, day, hour).timestamp()


def lines(tag: str, n: int = 10) -> str:
    return "".join(f"{tag}_value_{i} = compute_something({i})\n" for i in range(n))


def build(path) -> Repo:
    """2024: one commit. 2025: hand (Mar 3), claude a (Mar 4, removed Mar 10), claude b (Mar 5, moved in June), cursor c (Aug 9), docs (Aug 9)."""
    r = Repo(path)
    r.commit({"old.py": lines("old")}, "last year", at(12, 30, y=2024))
    r.commit({"hand.py": lines("hand")}, "feat: by hand", at(3, 3))
    r.commit({"a.py": lines("a")}, f"feat: a{CLAUDE}", at(3, 4))
    r.commit({"b.py": lines("b")}, f"feat: b{CLAUDE}", at(3, 5))
    r.remove("a.py", "drop a", at(3, 10))
    r.git("rm", "-q", "b.py")
    r.commit({"lib/b.py": lines("b")}, "move b", at(6, 1))
    r.commit({"c.py": lines("c", 30)}, f"feat: c{CURSOR}", at(8, 9, 2))
    r.commit({"README.md": lines("doc")}, "docs", at(8, 9))
    return r


def read(r: Repo, **kw) -> dict:
    return year.summarize(year.read_repo(str(r.path), year._start(2025), year._start(2026), kw.get("authors", []), kw.get("everyone", False)), 2025, NOW)


def test_counts_labels_and_what_is_still_there(tmp_path):
    s = read(build(tmp_path / "one"))
    assert (s["commits"], s["code_commits"], s["labelled"]) == (7, 5, 3)  # 2024 is out; the docs commit and the removal add no code
    assert s["tools"] == {"claude": 2, "cursor": 1}
    # added: hand 10, a 10, b 10, the move 10, c 30. Gone: a's 10. b's lines were moved, so they are still there.
    assert s["lines"] == {"added": 70, "standing": 60}
    assert s["rework"]["labelled"] == {"commits": 3, "reworked": 1}
    assert s["streak"] == 3 and s["streak_from"] == "2025-03-03" and s["busiest"] == {"day": "2025-08-09", "commits": 2}
    assert s["months"][2] == {"month": "Mar", "code": 3, "labelled": 2} and s["night"] == 1 and s["so_far"]
    assert s["first_labelled"]["day"] == "2025-03-04" and s["lasting"]["subject"] == "feat: c" and s["lasting"]["standing"] == 30


def test_the_one_pass_agrees_with_the_rule_the_other_commands_use(tmp_path):
    from aimpg import gitkept
    from aimpg.gone import deletions

    r = build(tmp_path / "one")
    rows = {x["sha"]: x for x in year.read_repo(str(r.path), year._start(2025), year._start(2026), [])}
    commits = gitkept.load_commits(str(r.path), year._start(2025), refs=["main"], reflog=False)
    for c in commits:
        code = {p: v for p, v in c.added.items() if p.endswith(".py")}
        assert rows[c.sha]["gone"] == len(list(deletions(code, c.ts, commits, 366 * year.DAY)))
        assert rows[c.sha]["gone30"] == len(list(deletions(code, c.ts, commits, 30 * year.DAY)))


def test_only_your_commits_unless_asked(tmp_path):
    r = build(tmp_path / "one")
    r.git("config", "user.email", "someone@example.com")
    r.git("config", "user.name", "Someone Else")
    r.commit({"theirs.py": lines("theirs")}, "feat: theirs", at(9, 1))
    assert read(r)["commits"] == 1
    assert read(r, authors=["T@example.com"])["commits"] == 8
    assert read(r, everyone=True)["commits"] == 8


def test_a_folder_of_repos_and_the_same_commit_in_two_clones(tmp_path):
    code = tmp_path / "code"
    one = build(code / "one")
    Repo(code / "group" / "two").commit({"x.py": lines("x")}, "feat: x", at(4, 1))
    Repo(code / "node_modules" / "dep").commit({"x.py": lines("x")}, "not mine to count", at(4, 1))
    one.git("clone", "-q", str(one.path), str(code / "copy"))
    one.git("worktree", "add", "-q", "-b", "side", str(code / "tree"))
    found = year.find_repos([code])
    assert sorted(os.path.basename(f) for f in found) == ["copy", "one", "two"]
    assert year.find_repos([code / "group" / "two"]) == [os.path.realpath(code / "group" / "two")]
    rows = [x for f in found for x in year.read_repo(f, year._start(2025), year._start(2026), [], True)]
    assert year.summarize(rows, 2025, NOW)["commits"] == 8


def test_command_text_card_and_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(card, "to_png", lambda svg: None)
    r = build(tmp_path / "secret-project")
    sha = next(x["sha"] for x in year.read_repo(str(r.path), year._start(2025), year._start(2026), []) if x["tool"])
    ledger.LEDGER.write_text(json.dumps({"k": {"sha": sha, "usd": 12.0}}))
    assert main(["year", str(r.path), "--year", "2025", "--share", str(tmp_path / "y.svg"), "--json", str(tmp_path / "y.json")]) == 0
    text = capsys.readouterr().out
    assert "YOUR 2025 IN CODE" in text and "60% of your code commits carry an AI tool's label (3 of 5)" in text and "Cursor 1" in text
    assert "86% of the code lines added this year are still there (60 of 70)" in text and "about $12 at list prices" in text
    assert "t@example.com" not in text
    svg = (tmp_path / "y.svg").read_text()
    assert "MY 2025 IN CODE" in svg and "60%" in svg and "secret-project" not in svg and "$" not in svg and "feat" not in svg
    assert "secret-project" not in text.split("Post text:")[1] and "t@example.com" not in (tmp_path / "y.json").read_text()


def test_no_labels_still_gives_a_year(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(card, "to_png", lambda svg: None)
    r = Repo(tmp_path / "plain")
    r.commit({"x.py": lines("x")}, "feat: x", at(4, 1))
    assert main(["year", str(r.path), "--year", "2025", "--share", str(tmp_path / "y.svg")]) == 0
    assert "0% of your code commits" in capsys.readouterr().out and "still there" in (tmp_path / "y.svg").read_text()


def test_nothing_to_show(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    assert main(["year", str(tmp_path / "empty")]) == 1 and "No git repos found" in capsys.readouterr().out
    r = build(tmp_path / "one")
    assert main(["year", str(r.path), "--year", "2019"]) == 1 and "No commits of yours from 2019" in capsys.readouterr().out
    assert main(["year", str(r.path), "--year", "3000"]) == 1
    Repo(tmp_path / "new")  # no commits at all: reported, not a crash
    assert main(["year", str(tmp_path / "new")]) == 1 and "Couldn't read new" in capsys.readouterr().out


def test_in_january_the_year_is_last_year(tmp_path, capsys):
    from argparse import Namespace

    r = build(tmp_path / "one")
    args = Namespace(paths=[r.path], year=None, author=[], everyone=False, share=None, json=None)
    assert year.main(args, now=datetime(2026, 1, 3).timestamp()) == 0
    out = capsys.readouterr().out
    assert "YOUR 2025 IN CODE" in out and "so far" not in out


def test_a_shallow_clone_does_not_credit_the_whole_project_to_its_oldest_commit(tmp_path, capsys):
    r = build(tmp_path / "one")
    r.git("clone", "-q", "--depth", "2", f"file://{r.path}", str(tmp_path / "cut"))
    assert main(["year", str(tmp_path / "cut"), "--year", "2025", "--everyone"]) == 0
    rows = year.read_repo(str(tmp_path / "cut"), year._start(2025), year._start(2026), [], True)
    assert [x["subject"] for x in rows] == ["docs"]
    assert "Shallow clone, so part of the year may be missing: cut" in capsys.readouterr().out
