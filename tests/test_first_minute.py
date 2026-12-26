"""What a new user meets first: the start screen, ordinary mistakes, shallow clones, and other people's clocks."""

import json
import subprocess

import pytest

from aimpg import gitkept, repo, year
from aimpg.cli import main


def git(cwd, *args, **env):
    import os

    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=Ann", "-c", "user.email=ann@x.io", *args], check=True, capture_output=True, env={**os.environ, **env})


def commit(cwd, name, when, text="a line that is long enough to count\n"):
    (cwd / name).write_text(text)
    git(cwd, "add", ".")
    git(cwd, "commit", "-qm", f"add {name}", GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)


def test_no_command_shows_where_to_start(capsys):
    assert main([]) == 0
    assert "report --demo" in capsys.readouterr().out


def test_ordinary_mistakes_get_one_line(tmp_path, capsys):
    (tmp_path / "bad.json").write_text("{nope")
    for argv, said in ((["verify", "--check", str(tmp_path / "gone.json")], "No such file"), (["submit", str(tmp_path / "bad.json")], "not valid JSON"),
                       (["replay", "select", str(tmp_path)], "not a git repo")):
        assert main(argv) == 1
        err = capsys.readouterr().err
        assert said in err and len(err.strip().splitlines()) == 1


def test_a_shallow_clone_is_told_to_fetch_the_rest(tmp_path):
    s = {"repo": "r", "from": 0, "to": 1, "days": 365, "shallow": True, "labelled": {"commits": 0}, "other": {"commits": 0}}
    assert "git fetch --unshallow" in repo.render(s) and "--days 730" not in repo.render(s)
    assert "--days 730" in repo.render({**s, "shallow": False})


@pytest.mark.parametrize("zone", ["UTC", "Asia/Tokyo"])
def test_year_uses_the_clock_of_whoever_committed(tmp_path, monkeypatch, zone):
    import time

    git(tmp_path, "init", "-qb", "main")
    commit(tmp_path, "a.py", "2026-03-10T21:30:00-0500")  # an evening in Lima, the small hours in UTC
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        rows = year.read_repo(str(tmp_path), year._start(2026), year._start(2027), [], everyone=True)
        s = year.summarize(rows, 2026, year._start(2027))
    finally:
        monkeypatch.undo()
        time.tzset()
    assert s["night"] == 0 and s["busiest"]["day"] == "2026-03-10"


def test_the_year_is_the_authors_too(tmp_path):
    git(tmp_path, "init", "-qb", "main")
    commit(tmp_path, "a.py", "2025-12-31T20:00:00-0500")  # already 2026 in most of the world
    assert year.read_repo(str(tmp_path), year._start(2026), year._start(2027), [], everyone=True) == []
    assert len(year.read_repo(str(tmp_path), year._start(2025), year._start(2026), [], everyone=True)) == 1


def test_git_notes_are_not_counted_as_commits(tmp_path):
    git(tmp_path, "init", "-qb", "main")
    commit(tmp_path, "a.py", "2026-03-10T12:00:00+0000")
    git(tmp_path, "notes", "--ref=aimpg", "add", "-m", json.dumps({"usd": 1}), "HEAD")
    assert [c.subject for c in gitkept.load_commits(str(tmp_path), year._start(2026), reflog=False)] == ["add a.py"]


def test_help_lists_each_command_once(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    first = [line.split()[0] for line in capsys.readouterr().out.splitlines() if line.startswith("  ") and line[2] != " " and not line.startswith(("  -", "  COMMAND"))]  # the same on every Python version
    assert len(first) == len(set(first)) == 17 and "limits" in first


def test_a_script_notices_when_there_was_nothing_to_export(tmp_path):
    logs = ["--logs", str(tmp_path / "a"), "--codex-logs", str(tmp_path / "b")]
    assert main(["export", "--csv", str(tmp_path / "x.csv"), *logs]) == 1 and not (tmp_path / "x.csv").exists()
    assert main(["report", *logs]) == 0


def test_notes_push_without_a_remote_says_so(tmp_path):
    from aimpg import team

    git(tmp_path, "init", "-qb", "main")
    with pytest.raises(gitkept.GitError, match="no remote called origin"):
        team.push(str(tmp_path))
