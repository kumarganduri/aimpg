"""`aimpg credits`: the share of commits that credit AI, and the same people before and after a change."""

import json

import pytest
from gitrepo import DAY, Repo

from aimpg import credits
from aimpg.cli import main

NOW = 1_798_200_000.0  # 25 December 2026
CLAUDE = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"


def commit(r: Repo, who: str, days: float, label: str = "") -> None:
    r.git("config", "user.email", f"{who}@example.com")
    r.git("config", "user.name", who)
    r.git("commit", "-q", "--allow-empty", "-m", f"work by {who}{label}", when=NOW - days * DAY)


def build(path, after_label: str = "") -> Repo:
    """12 people commit every 10 days and always credit AI until a change 40 days ago; after it, 2 of them still do.
    Another person never credits it, and one stops committing before the change."""
    r = Repo(path)
    for d in range(300, 0, -10):
        for i in range(12):
            commit(r, f"p{i}", d + i / 100, CLAUDE if d >= 40 or i < 2 else after_label)
        commit(r, "never", d + 0.5)
        if d > 45:
            commit(r, "left", d + 0.6, CLAUDE)
    return r


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    return str(build(tmp_path_factory.mktemp("credits") / "repo").path)


def test_the_same_people_are_followed_across_the_change(repo):
    change = NOW - 39 * DAY
    c = credits.summarize(repo, 365, (change, change), NOW)["change"]
    # "left" credited AI before but never committed again, and "never" had nothing to stop: neither is in the group
    assert (c["people"], c["stopped"]) == (12, 10)
    assert c["share_before"] == 1.0 and c["share_after"] == round(2 / 12, 3)
    assert len(c["earlier"]) == credits.MAX_EARLIER
    assert all(e["stopped"] == 0 and e["people"] == 13 for e in c["earlier"])  # ordinary months: nobody stops


def test_earlier_runs_never_reach_into_the_change(repo):
    rows = credits.read(repo, NOW - 365 * DAY)
    start = NOW - 39 * DAY
    # everything from the change on is thrown away: the earlier runs must not notice
    assert credits.earlier(rows, start, start) == credits.earlier([r for r in rows if r[0] < start], start, start)


def test_months_tools_and_people(repo):
    s = credits.summarize(repo, 365, None, NOW)
    assert s["commits"] == sum(n for n, _ in s["months"].values()) and s["credited"] == sum(a for _, a in s["months"].values())
    assert s["tools"] == {"claude": s["credited"]} and (s["people_crediting"], s["people"]) == (13, 14)
    assert "change" not in s


def test_the_report_names_nobody(repo, capsys, tmp_path):
    out = tmp_path / "c.json"
    args = type("A", (), {"path": repo, "changed": "2026-11-16", "days": 365, "json": out, "share": None})
    assert credits.main(args, NOW) == 0
    text = capsys.readouterr().out
    assert "10 of 12 (83%)" in text and "100% before" in text and "An ordinary month here (8 earlier dates" in text
    assert "example.com" not in text + out.read_text() and "p1" not in text
    assert json.loads(out.read_text())["change"]["stopped"] == 10


def test_few_people_are_not_compared(tmp_path):
    r = Repo(tmp_path / "small")
    for d in (60, 50, 20, 10):
        commit(r, "a", d, CLAUDE if d > 40 else "")
    change = NOW - 40 * DAY
    text = credits.render(credits.summarize(str(r.path), 365, (change, change), NOW))
    assert "1 of 1 (100%)" in text and "too few to say" in text and "ordinary month" not in text


def test_dates(capsys, repo):
    a, b = credits.parse_change("2026-10-09..2026-10-21")
    assert b - a == 12 * DAY and credits.parse_change("2026-10-09") == (a, a)
    for bad, says in (("9 October", "Can't read the date"), ("2026-10-21..2026-10-09", "Can't read the date"),
                      ("2027-03-01", "in the future"), ("2025-06-01", "too far back")):
        args = type("A", (), {"path": repo, "changed": bad, "days": 365, "json": None, "share": None})
        assert credits.main(args, NOW) == 1
        assert says in capsys.readouterr().out


def test_empty_period_and_not_a_repo(tmp_path, capsys):
    r = Repo(tmp_path / "old")
    commit(r, "a", 300)
    assert "No commits in that period" in credits.render(credits.summarize(str(r.path), 30, None, NOW))
    (tmp_path / "plain").mkdir()
    assert main(["credits", str(tmp_path / "plain")]) == 1
    assert "Can't read git history" in capsys.readouterr().out


def test_share_card_has_totals_only(repo, tmp_path, capsys, monkeypatch):
    from aimpg import card

    monkeypatch.setattr(card, "to_png", lambda svg: None)  # no browser needed here
    out = tmp_path / "cards" / "mine"
    args = type("A", (), {"path": repo, "changed": "2026-11-16", "days": 365, "json": None, "share": out})
    assert credits.main(args, NOW) == 0
    text = out.with_suffix(".svg").read_text()
    assert "100% to 17% of the same people" in text and "uvx aimpg credits" in text
    assert "example.com" not in text and "p1" not in text and str(repo) not in text
    assert "Share card:" in capsys.readouterr().out


def test_small_and_nearly_full_shares_are_not_rounded_away():
    assert [credits._small(x) for x in (0, 0.0002, 0.004, 0.07, 0.996, 1)] == ["0%", "0.1%", "0.4%", "7%", "99%", "100%"]
