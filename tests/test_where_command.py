"""`aimpg where`: which folders have AI-labelled commits reworked most, from git history alone."""

import json

from gitrepo import Repo, days_ago

from aimpg import where
from aimpg.cli import main

CLAUDE = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"


def lines(tag: str, n: int = 10) -> str:
    return "".join(f"{tag}_value_{i} = compute_something({i})\n" for i in range(n))


def work(r: Repo, folder: str, tag: str, n: int, start: float, reworked: int, label: str = CLAUDE) -> None:
    """`n` code commits half a day apart from `start` days ago in `folder`; the first `reworked` lose their file an hour later."""
    for i in range(n):
        when = days_ago(start - i * 0.5)
        r.commit({f"{folder}{tag}{i}.py": lines(f"{tag}{i}")}, f"feat: {tag}{i}{label}", when)
        if i < reworked:
            r.remove(f"{folder}{tag}{i}.py", f"drop {tag}{i}", when + 3600)


def build(path) -> Repo:
    """api/: 20 AI-labelled commits, 12 reworked. core/: 30, 2 reworked. tools/: 4, none. Other commits: 10 in api/, 1 reworked."""
    r = Repo(path)
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    work(r, "api/", "a", 20, 200, reworked=12)
    work(r, "core/", "c", 30, 180, reworked=2)
    work(r, "tools/", "t", 4, 160, reworked=0)
    work(r, "api/", "h", 10, 150, reworked=1, label="")
    return r


def test_folders_and_the_one_that_stands_out(tmp_path):
    s = where.summarize(str(build(tmp_path / "repo").path))
    assert s["labelled"] == {"commits": 54, "reworked": 14, "lines": 540, "lines_gone": 140}
    assert s["other"]["commits"] == 10 and s["other"]["reworked"] == 1
    by = {f["folder"]: f for f in s["folders"]}
    assert (by["api/"]["labelled"]["commits"], by["api/"]["labelled"]["reworked"], by["api/"]["stands_out"]) == (20, 12, True)
    assert (by["core/"]["labelled"]["commits"], by["core/"]["labelled"]["reworked"], by["core/"]["stands_out"]) == (30, 2, False)
    assert by["api/"]["other"] == {"commits": 10, "reworked": 1, "lines": 100, "lines_gone": 10}
    assert s["folders"][0]["folder"] == "api/" and s["cleanup"] is None
    text = where.render(s)
    assert "api/" in text and "60.0% (12 of 20)" in text and "◀ stands out" in text and "10.0% (1 of 10)" in text
    assert "1 smaller folder (fewer than 10 AI-labelled commits each), together: 0.0% (0 of 4)" in text
    assert "Whole repo, AI-labelled   25.9% (14 of 54)" in text
    assert len(s["worst"]) == 5 and all(w["gone"] == 10 and w["folder"] in ("api/", "core/") for w in s["worst"])
    assert "deleted mostly by" in text and "drop a" in text


def test_a_folder_holding_most_of_the_work_is_split_one_level_deeper(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    work(r, "src/api/", "a", 12, 200, reworked=6)
    work(r, "src/ui/", "u", 12, 180, reworked=0)
    work(r, "src/", "top", 11, 170, reworked=0)
    work(r, "docs_tools/", "d", 10, 160, reworked=0)
    names = {f["folder"] for f in where.summarize(str(r.path))["folders"]}
    assert names == {"src/api/", "src/ui/", "src/ (files directly in it)", "docs_tools/"}


def test_one_commit_that_deletes_many_ai_commits_is_named_and_set_aside(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    work(r, "old/", "o", 12, 200, reworked=0)
    work(r, "new/", "n", 12, 190, reworked=2)
    for i in range(12):
        (r.path / f"old/o{i}.py").unlink()
    r.git("add", "-A")
    r.git("commit", "-q", "-m", "remove the old engine", when=days_ago(185))
    s = where.summarize(str(r.path))
    c = s["cleanup"]
    assert c["subject"] == "remove the old engine" and c["commits"] == 12 and c["lines"] == 120
    assert s["labelled"]["reworked"] == 14 and c["without"]["reworked"] == 2
    text = where.render(s)
    assert "ONE COMMIT DID 86% OF THE DELETING" in text and "Setting it aside, AI-labelled commits were reworked 8.3% (2 of 24)." in text


def test_non_code_files_and_too_new_commits_are_left_out(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    r.commit({"docs/guide.md": lines("doc")}, f"docs: guide{CLAUDE}", days_ago(100))
    r.commit({"lib/x.py": lines("x")}, f"feat: x{CLAUDE}", days_ago(90))
    r.commit({"lib/y.py": lines("y")}, f"feat: y{CLAUDE}", days_ago(5))
    s = where.summarize(str(r.path))
    assert s["labelled"]["commits"] == 1 and [f["folder"] for f in s["folders"]] == ["lib/"]
    assert "No folder has 10 or more AI-labelled commits yet" in where.render(s)


def test_no_labelled_commits(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"lib/x.py": lines("x")}, "feat: x", days_ago(90))
    assert "No code commit in that period carries an AI tool's label" in where.render(where.summarize(str(r.path)))


def test_command_prints_writes_json_and_rejects_bad_input(tmp_path, capsys):
    r = build(tmp_path / "repo")
    out = tmp_path / "where.json"
    assert main(["where", str(r.path), "--json", str(out)]) == 0
    assert "WHERE AI-LABELLED WORK IS REDONE IN repo" in capsys.readouterr().out
    assert json.loads(out.read_text())["labelled"]["commits"] == 54
    assert main(["where", str(r.path), "--days", "30"]) == 1
    assert main(["where", str(tmp_path / "nowhere")]) == 1


def test_a_folder_where_other_commits_are_redone_as_often_is_busy_not_marked(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    work(r, "churn/", "a", 12, 200, reworked=8)
    work(r, "churn/", "h", 12, 190, reworked=8, label="")
    work(r, "calm/", "c", 40, 180, reworked=0)
    s = where.summarize(str(r.path))
    churn = next(f for f in s["folders"] if f["folder"] == "churn/")
    assert churn["busy"] and not churn["stands_out"]
    text = where.render(s)
    assert "busy for everyone" in text and "◀ stands out" not in text and "No folder stands out" in text
