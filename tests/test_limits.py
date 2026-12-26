"""`aimpg limits`: what 1% of a plan limit buys, worked out from readings and tokens whose answer is known."""

import json
from datetime import datetime, timezone

import pytest

from aimpg import limits, live
from aimpg.cli import main
from aimpg.cost import usage_cost
from aimpg.limits import Call, Reading, compare, windows
from aimpg.model import Usage

T0, WEEK, MODEL = 1_790_000_000, 7 * 86400, "gpt-6.1-sol"
CALL = Usage(fresh_in=100_000, output=10_000)
USD = usage_cost(CALL, MODEL)


def week(start, per_call, n=20, model=MODEL, first=0.0, limit="codex, plus plan"):
    """n calls ten minutes apart, each followed by a reading `per_call` points higher."""
    rs = [Reading(start, "Codex", limit, 10080, first, start + WEEK)]
    qs = []
    for i in range(1, n + 1):
        qs.append(Call(start + 600 * i - 5, model, CALL, limit))
        rs.append(Reading(start + 600 * i, "Codex", limit, 10080, first + per_call * i, start + WEEK))
    return rs, qs


def both(*weeks):
    return windows([r for w in weeks for r in w[0]], {"Codex": [q for w in weeks for q in w[1]]})


def test_work_per_point_is_the_known_answer():
    (w,) = both(week(T0, 1.0))
    assert w.points == 20 and w.calls == 20 and w.per_point == pytest.approx(USD)
    assert w.low < USD < w.high and w.error == 1.0  # whole percents: one point of rounding


def test_a_limit_that_buys_half_as_much_is_called():
    c = compare(both(week(T0, 1.0), week(T0 + WEEK, 2.0)))
    assert c["clear"] and c["change"] == pytest.approx(-0.5)


def test_a_small_difference_is_not_called():
    c = compare(both(week(T0, 1.0, n=6), week(T0 + WEEK, 1.0, n=7)))
    assert not c["clear"]


def test_using_more_is_not_a_smaller_plan():
    c = compare(both(week(T0, 1.0, n=20), week(T0 + WEEK, 1.0, n=60)))
    assert not c["clear"] and c["change"] == pytest.approx(0)


def test_a_different_model_is_not_compared():
    c = compare(both(week(T0, 1.0), week(T0 + WEEK, 2.0, model="gpt-6-luna")))
    assert c["then"] is None and not c["clear"]


def test_use_during_a_break_is_left_out():
    rs, qs = week(T0, 1.0, n=10)
    later, more = week(T0 + 40_000, 1.0, n=10, first=50.0)  # 10% when the break began, 50% when it ended
    later = [Reading(r.ts, r.agent, r.limit, r.minutes, r.used, T0 + WEEK) for r in later]
    (w,) = windows(rs + later, {"Codex": qs + more})
    assert w.away == 40 and w.points == 20 and w.per_point == pytest.approx(USD) and w.error == 2.0


def test_old_readings_are_dropped_however_often_an_idle_session_repeats_them():
    rs, qs = week(T0, 1.0, n=20)
    stale = [Reading(T0 + 600 * 15 + k, "Codex", rs[0].limit, 10080, 3.0, T0 + WEEK) for k in range(1, 6)]
    (w,) = windows([*rs, *stale], {"Codex": qs})
    assert w.points == 20 and w.per_point == pytest.approx(USD)


def test_an_early_reset_starts_a_new_window():
    rs, qs = week(T0, 1.0, n=20)
    again = [Reading(T0 + 600 * (20 + i), "Codex", rs[0].limit, 10080, float(i), T0 + WEEK) for i in range(1, 13)]
    assert [x.points for x in windows([*rs, *again], {"Codex": qs})] == [20, 11]


def test_a_repeated_call_counts_once():
    rs, qs = week(T0, 1.0)
    (w,) = windows(rs, {"Codex": qs + qs})
    assert w.calls == 20


def test_work_on_another_limit_or_an_api_key_is_not_charged_to_this_one():
    rs, qs = week(T0, 1.0)
    extra = [Call(q.ts + 1, q.model, q.usage, other) for q in qs for other in ("codex_other, plus plan", "")]
    (w,) = windows(rs, {"Codex": qs + extra})
    assert w.calls == 20 and w.per_point == pytest.approx(USD)


def test_two_accounts_at_once_give_no_figure():
    rs, qs = week(T0, 1.0)
    other = [Reading(r.ts + 7, r.agent, r.limit, r.minutes, r.used + 30, r.resets + 3 * 86400) for r in rs]
    ws = windows(rs + other, {"Codex": qs})
    assert len(ws) == 2 and not any(w.measured for w in ws) and "two accounts" in limits._why_not(ws[0])


def test_a_difference_under_a_third_or_a_different_share_of_cache_is_not_called():
    assert not compare(both(week(T0, 1.0, n=60), week(T0 + WEEK, 1.4, n=60)))["clear"]
    rs, qs = week(T0 + WEEK, 2.0)
    cached = [Call(q.ts, q.model, Usage(fresh_in=10_000, cache_read=90_000, output=10_000), q.limit) for q in qs]
    assert compare(both(week(T0, 1.0), (rs, cached)))["then"] is None


def test_whole_percents_sent_as_fractions_are_still_whole():
    rs, qs = week(T0, 1.0)
    (w,) = windows([Reading(r.ts, r.agent, r.limit, r.minutes, r.used / 100 * 100 + 4e-15, r.resets) for r in rs], {"Codex": qs})
    assert w.whole and w.error == 1.0


def test_a_rolling_limit_gives_no_figure_but_an_unused_one_may_drift():
    rs, qs = week(T0, 1.0, n=200)
    (w,) = windows([Reading(r.ts, r.agent, r.limit, r.minutes, r.used, r.ts + WEEK) for r in rs], {"Codex": qs})
    assert not w.measured and "rolls" in limits._why_not(w)
    idle = [Reading(T0 - 5000 * k, "Codex", rs[0].limit, 10080, 0.0, T0 - 5000 * k + WEEK) for k in range(1, 20)]
    assert windows([*idle, *rs], {"Codex": qs})[-1].measured


def test_no_price_or_too_few_points_gives_no_figure():
    (w,) = both(week(T0, 1.0, model="gpt-unknown"))
    assert not w.measured and "known price" in limits._why_not(w)
    (w,) = both(week(T0, 1.0, n=3))
    assert not w.measured and "too few" in limits._why_not(w)


def _log(path, start, per_call, n=20):
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()  # noqa: E731
    rows = [{"timestamp": iso(start), "type": "turn_context", "payload": {"model": MODEL, "cwd": "/secret/repo"}}]
    for i in range(n + 1):
        usage = {"input_tokens": 100_000, "cached_input_tokens": 0, "output_tokens": 10_000, "reasoning_output_tokens": 4_000, "total_tokens": 110_000}
        rows.append({"timestamp": iso(start + 600 * i), "type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": usage}, "rate_limits": {
            "limit_id": "codex", "plan_type": "plus", "secondary": {"used_percent": per_call * i, "window_minutes": 10080, "resets_at": start + WEEK}, "primary": None}}})
    path.write_text("\n".join(map(json.dumps, rows)) + "\n{broken \"rate_limits\"\n")


def test_command_from_logs_to_evidence(tmp_path, capsys):
    logs = tmp_path / "codex"
    logs.mkdir()
    now = datetime.now().timestamp()
    _log(logs / "rollout-a.jsonl", now - 14 * 86400, 1.0)
    _log(logs / "rollout-b.jsonl", now - 6 * 86400, 2.0)
    assert main(["limits", "--codex-logs", str(logs), "--evidence", str(tmp_path / "e.md"), "--json", str(tmp_path / "e.json")]) == 0
    out = capsys.readouterr().out
    assert "CODEX, weekly limit  (codex, plus plan)" in out and "1% of the limit went with 50% less work on this machine" in out and "somewhere else" in out
    text = (tmp_path / "e.md").read_text()
    assert "secret" not in text and "0% → 40%" in text
    assert [w["usd_per_point"] for w in json.loads((tmp_path / "e.json").read_text())] == [pytest.approx(USD, abs=1e-3), pytest.approx(USD / 2, abs=1e-3)]


def test_nothing_recorded_says_what_to_do(tmp_path, capsys):
    assert main(["limits", "--codex-logs", str(tmp_path)]) == 0
    assert "aimpg live install" in capsys.readouterr().out


def test_status_line_saves_each_change_once():
    data = {"rate_limits": {"five_hour": {"used_percentage": 10, "resets_at": T0 + 18000}, "seven_day": {"used_percentage": 23.5, "resets_at": T0 + WEEK}}}
    for i in range(3):
        live.record_limits(data, T0 + i)
    data["rate_limits"]["five_hour"]["used_percentage"] = 12
    live.record_limits(data, T0 + 9)
    live.record_limits({"rate_limits": {"five_hour": None}}, T0 + 10)
    live.record_limits({}, T0 + 11)
    got = list(limits.claude_readings())
    assert [(r.minutes, r.used) for r in got] == [(300, 10), (10080, 23.5), (300, 12)]


def test_status_line_file_survives_damage_and_idle_sessions():
    path = live.limits_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\xff\xfe\n{"window": [1], "ts": 1}\n{"ts": 17900')  # a bad byte, a wrong shape, a line cut short
    line = lambda used: {"rate_limits": {"five_hour": {"used_percentage": used, "resets_at": T0 + 18000}}}  # noqa: E731
    for i in range(200):
        live.record_limits(line(40 if i % 2 else 10), T0 + i)  # two idle sessions, each redrawing its own old number
    assert [r.used for r in limits.claude_readings()] == [10, 40]
