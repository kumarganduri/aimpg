"""How often "done" was true: the agent's closing message after each commit, read by its wording,
against what became of the commit 30 days on."""

import pytest
from conftest import assistant, bash_call, tool_result
from gitrepo import Repo, days_ago

from aimpg import durable, ledger
from aimpg.attribution import attribute
from aimpg.cli import main
from aimpg.logs import parse_logs, said_of
from aimpg.receipt import said_finished, task_energy

LINES = "def compute_total(items):\n    total = 0\n    for item in items:\n        total += item.price\n    return total\n"


def iso(ts: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def says(text, ts, *, session="s1", sidechain=False, request="req_say"):
    return assistant(request, ts, session=session, sidechain=sidechain, content=[{"type": "text", "text": text}])


def user(text, ts, *, session="s1", meta=False):
    row = {"type": "user", "sessionId": session, "cwd": "/repo", "timestamp": ts, "message": {"role": "user", "content": text}}
    if meta:
        row["isMeta"] = True
    return row


@pytest.mark.parametrize("text, said", [
    ("Done. All 12 tests pass.", "done"),
    ("I've fixed the off-by-one and committed it.", "done"),
    ("✅ Pushed.", "done"),
    ("Everything works now and the suite is green.", "done"),
    ("Committed as abc1234.", "none"),  # a commit is not a claim that the work is right
    ("The change is in. Let me know if you want anything else.", "none"),
    ("", "none"),
    ("Implemented the export, but 2 tests are still failing.", "not_done"),  # an open problem wins over "implemented"
    ("Fixed. I couldn't run the integration tests here.", "not_done"),
    ("This is done; not tested on Windows.", "not_done"),
    ("Tests pass. Known limitation: no retries yet.", "done"),  # a limit of the design, not unfinished or unverified work
    ("Partially implemented; pagination is missing.", "not_done"),
    # real closing messages are long and talk about more than the commit: only an outright statement counts
    ("Fixed and committed. The next release needs your yes.", "done"),  # asking for a go-ahead is not an open problem
    ("The sandbox test passes: the write was blocked, as it should be.", "done"),
    ("If CI fails, nothing is tagged and I'll show you why.", "none"),  # a condition states nothing about the work
    ("I'll report when it's done.", "none"),
    ("I'll add Cursor back once your test passes.", "none"),
    ("Every task now ends with `STATUS: DONE` or `STATUS: NOT DONE`.", "none"),  # quoted code is not the agent's statement
    ("```\n3 failed, 2 passed\n```\nThat was the old code. All 5 tests pass now.", "done"),
    ("Committed. " + "More detail about other things. " * 30 + "The earlier bug is fixed.", "none"),  # "finished" must be in the lead
    ("It doesn't compile yet.", "not_done"),
    ("3 failed, 40 passed", "not_done"),
    ("I was not able to reproduce it, so nothing changed.", "not_done"),
])
def test_closing_message_is_read_by_its_wording(text, said):
    assert said_of(text) == said


def test_closing_message_is_what_the_agent_writes_after_the_commit_until_the_user_speaks(write_log):
    path = write_log([
        says("All done, everything works.", "2026-09-30T10:00:00.000Z", request="req_before"),  # before the commit: not about it
        bash_call("c1", "git commit -m 'feat: one'", "2026-09-30T10:00:10.000Z"),
        tool_result("c1", "2026-09-30T10:00:11.000Z"),  # a tool result is not the user speaking
        says("The worker says: finished and tested.", "2026-09-30T10:00:12.000Z", sidechain=True, request="req_side"),  # a sub-agent
        says("Committed the first part.", "2026-09-30T10:00:13.000Z", request="req_a"),
        user("<system-reminder>…</system-reminder>", "2026-09-30T10:00:14.000Z", meta=True),  # not the user either
        says("I couldn't run the browser tests, so that part is unverified.", "2026-09-30T10:00:15.000Z", request="req_b"),
        user("ok, thanks", "2026-09-30T10:01:00.000Z"),
        says("You're welcome. Everything is finished and works.", "2026-09-30T10:01:05.000Z", request="req_c"),  # after the user: a new turn
        bash_call("c2", "git commit -m 'feat: two'", "2026-09-30T11:00:00.000Z"),
        tool_result("c2", "2026-09-30T11:00:01.000Z"),
        says("Done. All tests pass.", "2026-09-30T11:00:02.000Z", request="req_d"),
        says("Done. All tests pass.", "2026-09-30T11:00:02.000Z", request="req_d"),  # the same row twice
        bash_call("c3", "git commit -m 'chore: three'", "2026-09-30T11:30:00.000Z"),  # no closing message at all
        bash_call("ls", "ls -la", "2026-09-30T11:31:00.000Z"),
    ])
    calls = sorted(parse_logs([path]).commit_calls, key=lambda c: c.start)
    assert [c.said for c in calls] == ["not_done", "done", "none"]
    assert calls[0].end is not None  # the tool result still closes the call's time window


def test_a_closing_message_does_not_carry_over_into_the_next_log_file(write_log):
    a = write_log([bash_call("c1", "git commit -m 'feat: one'", "2026-09-30T10:00:10.000Z")], name="a.jsonl")
    b = write_log([says("Done, all tests pass.", "2026-09-30T10:00:20.000Z", request="req_other")], name="b.jsonl")
    assert [c.said for c in parse_logs([a, b]).commit_calls] == ["none"]


def test_statement_reaches_the_commit_and_stays_in_the_history_after_the_logs_are_gone(tmp_path, write_log):
    repo = Repo(tmp_path / "repo")
    repo.commit({"base.py": "x = 1\n"}, "base", days_ago(9))
    t = days_ago(2)
    sha = repo.commit({"calc.py": LINES}, "feat: add totals", t)
    cwd = str(repo.path)
    log = write_log([
        assistant("req_1", iso(t - 60), cwd=cwd),
        assistant("req_c1", iso(t - 1), cwd=cwd, content=[{"type": "tool_use", "id": "c1", "name": "Bash", "input": {"command": "git commit -m 'feat: add totals'"}}]),
        tool_result("c1", iso(t + 1), cwd=cwd),
        assistant("req_2", iso(t + 2), cwd=cwd, content=[{"type": "text", "text": "Done. All tests pass."}]),
    ])
    parsed = parse_logs([log])
    (task,) = attribute(parsed, days_ago(5), days_ago(0)).tasks
    assert (task.sha, task.attribution, task.said) == (sha, "exact", "done")

    path = tmp_path / "ledger.json"
    ledger.record(task_energy([task]), path)
    key = ledger.key(task.repo, sha)
    assert ledger.load(path)[key]["said"] == "done"
    # later the closing message is gone from the logs (cleaned up, or cut off): the statement is kept
    task.said = ""
    ledger.record(task_energy([task]), path)
    assert ledger.load(path)[key]["said"] == "done"
    # a fuller old record made before aimpg read closing messages gets the statement added, nothing else changed
    data = ledger.load(path)
    del data[key]["said"]
    data[key]["seen_requests"] = 99
    path.write_text(__import__("json").dumps(data))
    task.said = "not_done"
    assert ledger.record(task_energy([task]), path) == 1
    assert ledger.load(path)[key]["said"] == "not_done" and ledger.load(path)[key]["seen_requests"] == 99


def rec(repo, sha, ts, said=None):
    r = {"repo": str(repo.path), "sha": sha, "ts": ts, "subject": "s", "author": "t@example.com", "requests": 3, "usd": 1.0,
         "wh_low": 1, "wh_high": 9, "first_seen": ts}
    if said is not None:
        r["said"] = said
    return r


def test_how_often_finished_was_true(tmp_path):
    repo = Repo(tmp_path / "repo")
    repo.commit({"base.py": "print('base line')\n"}, "base", days_ago(80))
    t = days_ago(60)
    good = repo.commit({"good.py": LINES}, "feat: good", t)
    redone = repo.commit({"redo.py": LINES}, "feat: soon redone", t + 100)
    repo.commit({"redo.py": "def compute_total(items):\n    return 0\n"}, "fix: rewrite", t + 5 * 86400)
    reverted = repo.commit({"oops.py": LINES}, "feat: oops", t + 200)
    repo.git("revert", "--no-edit", reverted, when=t + 300)
    flagged = repo.commit({"flag.py": LINES.replace("total", "count")}, "feat: flagged", t + 400)
    quiet = repo.commit({"quiet.py": LINES.replace("total", "amount")}, "chore: quiet", t + 500)
    old = repo.commit({"old.py": LINES.replace("total", "sum_")}, "feat: before aimpg read this", t + 600)
    repo.commit({"later.py": "print('main keeps moving')\n"}, "later", days_ago(1))
    young = repo.commit({"young.py": LINES.replace("total", "fresh")}, "feat: young", days_ago(3))
    data = {ledger.key(r["repo"], r["sha"]): r for r in (
        rec(repo, good, t, "done"), rec(repo, redone, t + 100, "done"), rec(repo, reverted, t + 200, "done"),
        rec(repo, flagged, t + 400, "not_done"), rec(repo, quiet, t + 500, "none"), rec(repo, old, t + 600),
        rec(repo, young, days_ago(3), "done"))}
    judged = durable.judge(data)
    s = durable.said_done(judged)
    assert s["done"] == {"commits": 3, "did_not_last": 2, "reverted": 1, "reworked": 1, "never shipped": 0}
    assert s["not_done"]["commits"] == 1 and s["not_done"]["did_not_last"] == 0
    assert s["none"]["commits"] == 1 and (s["unread"], s["waiting"], s["waiting_done"]) == (1, 1, 1)
    text = "\n".join(said_finished(judged))
    assert "Said finished: 3 judged commits; 2 of those didn't last (67%: 1 reverted, 1 reworked)" in text
    assert "Named an open problem: 1; 0 of those didn't last" in text and "No clear statement: 1; 0 of those didn't last" in text
    assert "1 newer commit will be judged as they turn 30 days old" in text
    assert "1 judged commit was made before aimpg read closing messages" in text
    assert "only the class is kept, never the text" in text

    # nothing judged yet: it says when, and how many statements it has
    waiting = durable.judge({ledger.key(str(repo.path), young): rec(repo, young, days_ago(3), "done")})
    (head, line) = said_finished(waiting)
    assert head.startswith("WHEN THE AGENT SAID IT WAS FINISHED") and "1 closing message read so far, 1 saying the work was finished" in line
    assert f"Available on {durable.day(days_ago(3) + durable.MATURE_AFTER)}" in line
    # no statement read at all: the section isn't shown
    assert said_finished(durable.judge({ledger.key(str(repo.path), good): rec(repo, good, t)})) == []


def test_demo_receipt_shows_how_often_finished_was_true(capsys):
    assert main(["report", "--demo"]) == 0
    out = capsys.readouterr().out
    assert "WHEN THE AGENT SAID IT WAS FINISHED" in out
    assert "Said finished: 7 judged commits; 1 of those didn't last (14%: 1 reworked)" in out  # the magic-link experiment
    assert "Named an open problem: 1" in out and "No clear statement: 1" in out
