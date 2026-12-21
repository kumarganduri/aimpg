"""`aimpg rules`: commits before and after the AI instruction files changed, from git history alone."""

import json

from gitrepo import Repo, days_ago

from aimpg import rules
from aimpg.cli import main

CLAUDE = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"
RULES = "".join(f"- rule number {i}: always do the thing\n" for i in range(20))


def lines(tag: str, n: int = 10) -> str:
    return "".join(f"{tag}_value_{i} = compute_something({i})\n" for i in range(n))


def work(r: Repo, tag: str, n: int, start: float, reworked: int, label: str = CLAUDE) -> None:
    """`n` code commits half a day apart from `start` days ago; the first `reworked` lose their file an hour later."""
    for i in range(n):
        when = days_ago(start - i * 0.5)
        r.commit({f"{tag}{i}.py": lines(f"{tag}{i}")}, f"feat: {tag}{i}{label}", when)
        if i < reworked:
            r.remove(f"{tag}{i}.py", f"drop {tag}{i}", when + 3600)


def build(path, file_at: float | None = 150, rules_text: str = RULES) -> Repo:
    """25 AI-labelled and 25 other commits 200 to 187 days old, an instructions file at `file_at` days ago,
    then 25 and 25 more from 140 days ago. Before: 10 AI and 5 other reworked. After: 5 and 5."""
    r = Repo(path)
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    work(r, "ai_before", 25, 200, reworked=10)
    work(r, "hand_before", 25, 187, reworked=5, label="")
    if file_at is not None:
        r.commit({"CLAUDE.md": rules_text}, "docs: instructions for agents", days_ago(file_at))
    work(r, "ai_after", 25, 140, reworked=5)
    work(r, "hand_after", 25, 127, reworked=5, label="")
    return r


def test_before_and_after_the_first_file(tmp_path):
    s = rules.summarize(str(build(tmp_path / "repo").path))
    before, after = s["first"]["before"], s["first"]["after"]
    assert (before["labelled"], after["labelled"]) == ({"commits": 25, "reworked": 10}, {"commits": 25, "reworked": 5})
    assert (before["other"], after["other"]) == ({"commits": 25, "reworked": 5}, {"commits": 25, "reworked": 5})
    assert s["files"] == ["CLAUDE.md"] and len(s["periods"]) == 2 and s["periods"][1]["change"]["first"]
    assert not s["periods"][0]["has_file"] and s["periods"][1]["has_file"]
    text = rules.render(s)
    assert "40.0% (10 of 25)" in text and "20.0% (5 of 25)" in text
    assert "AI-labelled commits: 20.0 points lower after the file was added. Other commits: unchanged." in text
    assert "Compared with the other commits, AI-labelled ones moved 20.0 points down." in text
    assert "no instructions file" in text and "first file" in text and "not an experiment" in text


def test_when_both_groups_move_together_it_says_the_project_changed(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    work(r, "ai_before", 20, 200, reworked=10)
    work(r, "hand_before", 20, 187, reworked=10, label="")
    r.commit({"AGENTS.md": RULES}, "docs: agents file", days_ago(150))
    work(r, "ai_after", 20, 140, reworked=4)
    work(r, "hand_after", 20, 127, reworked=4, label="")
    text = rules.render(rules.summarize(str(r.path)))
    assert "Both groups moved about the same, so this looks like the project changing, not the file." in text


def test_a_small_change_does_not_start_a_period(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"CLAUDE.md": RULES}, "docs: instructions", days_ago(390))  # the file predates every code commit read
    work(r, "ai_before", 25, 200, reworked=10)
    r.commit({"CLAUDE.md": RULES + "- one more rule\n"}, "docs: one more rule", days_ago(160))
    work(r, "ai_after", 25, 140, reworked=5)
    s = rules.summarize(str(r.path))
    assert s["first"] is None and len(s["periods"]) == 1 and s["changes_inside"] == 1
    text = rules.render(s)
    assert "The first file was added before this period" in text and "All of them together" in text
    assert "30.0% (15 of 50)" in text and "Other, reworked" not in text


def test_a_change_with_too_few_commits_on_one_side_does_not_start_a_period(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"CLAUDE.md": RULES}, "docs: instructions", days_ago(400))
    work(r, "early", 5, 200, reworked=1)
    r.commit({"CLAUDE.md": RULES * 3}, "docs: rewrite the instructions", days_ago(190))
    work(r, "late", 30, 180, reworked=3)
    s = rules.summarize(str(r.path))
    assert len(s["periods"]) == 1 and s["periods"][0]["labelled"] == {"commits": 35, "reworked": 4}


def test_nested_and_other_tools_files_count(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))
    r.commit({"packages/api/CLAUDE.md": RULES, ".cursor/rules/style.mdc": RULES, ".github/copilot-instructions.md": RULES,
              "README.md": RULES}, "docs: instructions", days_ago(100))
    got = rules.changes(str(r.path), days_ago(365))
    assert len(got) == 1 and got[0]["files"] == [".cursor/rules/style.mdc", ".github/copilot-instructions.md", "packages/api/CLAUDE.md"]
    assert got[0]["added"] == 60


def test_no_file_and_no_labels_are_said_plainly(tmp_path):
    never = rules.render(rules.summarize(str(build(tmp_path / "a", file_at=None).path)))
    assert "has never had an instructions file" in never
    r = Repo(tmp_path / "b")
    r.commit({"CLAUDE.md": RULES}, "docs: instructions", days_ago(300))
    work(r, "hand", 5, 200, reworked=0, label="")
    assert "No code commit in that period carries an AI tool's label" in rules.render(rules.summarize(str(r.path)))


def test_command_prints_writes_json_and_rejects_bad_input(tmp_path, capsys):
    r = build(tmp_path / "repo")
    out = tmp_path / "rules.json"
    assert main(["rules", str(r.path), "--json", str(out)]) == 0
    assert "AI INSTRUCTION FILES IN repo" in capsys.readouterr().out
    assert json.loads(out.read_text())["first"]["after"]["labelled"]["commits"] == 25
    assert main(["rules", str(r.path), "--days", "30"]) == 1
    (tmp_path / "plain").mkdir()
    assert main(["rules", str(tmp_path / "plain")]) == 1
    assert "Can't read git history" in capsys.readouterr().out
