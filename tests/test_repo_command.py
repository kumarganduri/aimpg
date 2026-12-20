"""`aimpg repo`: the labelled-versus-other comparison on one git repo, from history alone."""

import json
import subprocess

from gitrepo import Repo, days_ago

from aimpg import repo as repo_cmd
from aimpg.cli import main

CLAUDE = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"


def lines(tag: str, n: int = 10) -> str:
    return "".join(f"{tag}_value_{i} = compute_something({i})\n" for i in range(n))


def build(path, labelled: int, other: int, rework_labelled: int = 0, rework_other: int = 0) -> Repo:
    """A repo with `labelled` AI-labelled and `other` plain code commits 100 to 60 days old; the first
    `rework_*` of each group have their file deleted a day later."""
    r = Repo(path)
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(400))  # outside the default window
    plan = [(f"ai{i}", CLAUDE, i < rework_labelled) for i in range(labelled)] + [(f"hand{i}", "", i < rework_other) for i in range(other)]
    for n, (tag, label, rework) in enumerate(plan):
        when = days_ago(100 - n * 0.5)
        r.commit({f"{tag}.py": lines(tag)}, f"feat: {tag}{label}", when)
        if rework:
            r.remove(f"{tag}.py", f"drop {tag}", when + 3600)
    return r


def test_summary_counts_both_groups_and_compares_them(tmp_path):
    r = build(tmp_path / "repo", labelled=30, other=30, rework_labelled=3, rework_other=6)
    s = repo_cmd.summarize(str(r.path))
    assert (s["labelled"]["commits"], s["labelled"]["reworked"]) == (30, 3)
    assert (s["other"]["commits"], s["other"]["reworked"]) == (30, 6)  # the "drop" commits add no lines, so they are not code commits
    assert s["tools"] == {"claude": 30} and s["enough"]
    assert abs(s["ratio"] - 0.5) < 1e-9
    text = repo_cmd.render(s)
    assert "10.0%   (3 of 30)" in text and "20.0%   (6 of 30)" in text
    assert "0.50 times as often" in text and "less often than the others" in text
    assert "shallow" not in text


def test_too_few_commits_shows_rates_but_no_comparison(tmp_path):
    r = build(tmp_path / "repo", labelled=3, other=4, rework_labelled=1)
    s = repo_cmd.summarize(str(r.path))
    assert not s["enough"] and s["ratio"] is None
    text = repo_cmd.render(s)
    assert "33.3%   (1 of 3)" in text and "Too few commits to compare" in text and "times as often:" not in text


def test_a_repo_where_every_commit_is_labelled_shows_one_group_and_no_empty_column(tmp_path):
    r = build(tmp_path / "repo", labelled=4, other=0, rework_labelled=1)
    text = repo_cmd.render(repo_cmd.summarize(str(r.path)))
    assert "Every code commit here carries an AI tool's label: 4   (claude 4)" in text
    assert "no other commits to compare" in text and "25.0%   (1 of 4)" in text and "REVERTED OUTRIGHT   0 of 4" in text
    assert "Other" not in text and "Too few" not in text and "—" not in text.split("BY SIZE")[0]


def test_no_labels_says_so_without_claiming_no_ai(tmp_path):
    r = build(tmp_path / "repo", labelled=0, other=3)
    text = repo_cmd.render(repo_cmd.summarize(str(r.path)))
    assert "No commit in that period carries an AI tool's label" in text and "does not mean no AI" in text
    assert "REWORKED" not in text


def test_commits_newer_than_30_days_are_not_judged_and_an_empty_period_is_explained(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"new.py": lines("new")}, "feat: new" + CLAUDE, days_ago(5))
    s = repo_cmd.summarize(str(r.path))
    assert s["labelled"]["commits"] == 0 and s["other"]["commits"] == 0
    assert "No code commits in that period" in repo_cmd.render(s)


def test_command_prints_writes_json_and_works_from_a_subfolder(tmp_path, capsys):
    r = build(tmp_path / "repo", labelled=2, other=2)
    (r.path / "sub").mkdir()
    out = tmp_path / "out.json"
    assert main(["repo", str(r.path / "sub"), "--json", str(out)]) == 0
    assert "AI-LABELLED COMMITS IN repo" in capsys.readouterr().out
    assert json.loads(out.read_text())["labelled"]["commits"] == 2


def test_command_refuses_a_folder_that_is_not_a_repo_and_a_window_too_short_to_judge(tmp_path, capsys):
    assert main(["repo", str(tmp_path)]) == 1
    assert "Can't read git history" in capsys.readouterr().out
    r = build(tmp_path / "repo", labelled=1, other=1)
    assert main(["repo", str(r.path), "--days", "30"]) == 1
    assert "more than 30" in capsys.readouterr().out


def test_empty_repo_and_shallow_clone(tmp_path, capsys):
    empty = Repo(tmp_path / "empty")
    assert main(["repo", str(empty.path)]) == 1
    assert "no commits yet" in capsys.readouterr().out
    r = build(tmp_path / "full", labelled=2, other=2)
    subprocess.run(["git", "clone", "-q", "--depth", "3", f"file://{r.path}", str(tmp_path / "shallow")], check=True, capture_output=True)
    assert "shallow clone" in repo_cmd.render(repo_cmd.summarize(str(tmp_path / "shallow")))


def no_png(monkeypatch):
    from aimpg import card

    monkeypatch.setattr(card, "to_png", lambda p: None)  # no browser in tests


def test_share_card_leads_with_the_comparison_when_there_are_enough_commits(tmp_path, monkeypatch):
    no_png(monkeypatch)
    r = build(tmp_path / "repo", labelled=30, other=30, rework_labelled=3, rework_other=6)
    s = repo_cmd.summarize(str(r.path))
    parts = repo_cmd.card_parts(s)
    assert parts["big"] == "0.50×" and "same size" in parts["label"]
    assert ("AI-labelled, reworked within 30 days", "10.0%") in parts["rows"] and ("Other commits, reworked within 30 days", "20.0%") in parts["rows"]
    svg_path, png = repo_cmd.write_card(s, tmp_path / "out" / "card.png")
    assert svg_path.name == "card.svg" and png is None
    text = svg_path.read_text()
    assert "AI-LABELLED COMMITS · REPO" in text and "0.50×" in text and "uvx aimpg repo" in text and "small sample" in text
    post = repo_cmd.post_text(s)
    assert "\n" not in post and "In repo, 10.0% of 30 AI-labelled commits" in post and "0.50× as often" in post and "uvx aimpg repo" in post


def test_share_card_shows_rates_without_a_ratio_when_there_are_too_few(tmp_path):
    r = build(tmp_path / "repo", labelled=3, other=4, rework_labelled=1)
    s = repo_cmd.summarize(str(r.path))
    parts = repo_cmd.card_parts(s)
    assert parts["big"] == "33.3%" and "Too few commits" in parts["note"] and "×" not in repo_cmd.card_svg(parts)
    assert "as often" not in repo_cmd.post_text(s)


def test_share_card_for_a_repo_where_every_commit_is_labelled(tmp_path):
    r = build(tmp_path / "repo", labelled=4, other=0, rework_labelled=1)
    s = repo_cmd.summarize(str(r.path))
    parts = repo_cmd.card_parts(s)
    assert parts["big"] == "25.0%" and parts["rows"][0] == ("AI-labelled code commits (all of them)", "4")
    assert "every code commit carries an AI label (4); 25.0% were reworked" in repo_cmd.post_text(s)


def test_share_card_can_leave_the_name_out_and_escapes_it(tmp_path):
    r = build(tmp_path / "a<b>&co", labelled=2, other=2)
    s = repo_cmd.summarize(str(r.path))
    named = repo_cmd.card_svg(repo_cmd.card_parts(s))
    assert "A&lt;B&gt;&amp;CO" in named and "<B>" not in named
    hidden = repo_cmd.card_svg(repo_cmd.card_parts(s, name=False))
    assert "IN MY REPO" in hidden and "CO" not in hidden.split("</style>")[1].split("uvx")[0].replace("COMMITS", "")
    assert repo_cmd.post_text(s, name=False).startswith("In my repo,")


def test_share_option_writes_the_card_and_says_what_is_on_it(tmp_path, monkeypatch, capsys):
    no_png(monkeypatch)
    r = build(tmp_path / "repo", labelled=2, other=2)
    assert main(["repo", str(r.path), "--share", str(tmp_path / "c.svg"), "--no-name"]) == 0
    out = capsys.readouterr().out
    assert (tmp_path / "c.svg").is_file() and "Share card:" in out and "the repo's name is left out" in out and "Post text:  In my repo," in out


def test_share_option_writes_nothing_when_no_commit_is_labelled(tmp_path, monkeypatch, capsys):
    no_png(monkeypatch)
    r = build(tmp_path / "repo", labelled=0, other=3)
    assert main(["repo", str(r.path), "--share", str(tmp_path / "c.svg")]) == 0
    assert not (tmp_path / "c.svg").exists() and "No share card" in capsys.readouterr().out
