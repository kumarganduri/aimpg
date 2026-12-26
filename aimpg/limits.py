"""`aimpg limits`: how much work does 1% of your plan's limit buy, and has that changed?

A subscription shows a percentage and a reset time. It does not say what a percent is worth, so nobody can tell
"my plan got smaller" from "I used more". This works it out from two things already on the machine: the limit
readings the agent was given, and the tokens it used between them, priced at API list prices.

    Codex         writes a reading into its session log with every model call, so past weeks work on the first run
    Claude Code   gives readings only to its status line; `aimpg live install` saves them from then on

What it cannot see is use on another machine or in a chat app that shares the limit. A rise during a long break is
such use and is left out, with the work around it. The rest is a range, because readings may be rounded to a whole
percent, and a change is only called when the two ranges do not touch.

Nothing is uploaded.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from aimpg import codex_logs, live
from aimpg.cost import usage_cost
from aimpg.logs import DEFAULT_ROOT, iter_log_files, parse_logs, parse_ts
from aimpg.model import Request

DAY = 86400
BREAK = 1800  # no reading for this long, and the limit still moved by AWAY or more: it was used somewhere else
AWAY = 2.0
MIN_POINTS = 5.0  # fewer percentage points than this: rounding is too large a part of it to give a figure
EARLY_RESET = 5.0  # a fall of this much that stays is a reset before its time; a smaller or passing one is an old reading
SAME_MIX = 0.25  # two windows are compared only if at most this share of the work moved to other models
UNPRICED = 0.10  # more calls than this on models without a known price: no figure
ROWS = 8

# Announced changes that move these numbers by themselves. (agent, first day, last day, what, where it says so)
KNOWN = (
    ("Claude Code", "2026-12-21", "2027-01-03", "Anthropic's holiday offer: usage counts half, so 1% should buy about twice as much",
     "https://support.claude.com/en/articles/19096155-holiday-2026-usage-promotion"),
    ("Codex", "2026-12-14", "2027-01-31", "OpenAI merged the ChatGPT and Codex limits: ChatGPT use now counts too, and aimpg cannot see it",
     "https://help.openai.com/en/articles/6825453-chatgpt-release-notes"),
)


@dataclass(frozen=True)
class Reading:
    ts: float
    agent: str  # "Codex" or "Claude Code"
    limit: str  # the provider's id for the limit, with the plan: only readings of the same limit are compared
    minutes: int  # how long the window is
    used: float  # percent
    resets: float


@dataclass
class Window:
    agent: str
    limit: str
    minutes: int
    start: float
    end: float
    resets: float
    first: float
    last: float
    points: float = 0.0  # percentage points that rose while this machine was working
    away: float = 0.0  # points that rose during a break: used somewhere else
    breaks: int = 0
    usd: float = 0.0
    calls: int = 0
    unpriced: int = 0
    models: Counter = field(default_factory=Counter)
    whole: bool = True  # every reading was a whole percent

    @property
    def error(self) -> float:
        """How far `points` can be off: each stretch of readings has two ends, each rounded by up to half a percent."""
        return (1.0 if self.whole else 0.1) * (1 + self.breaks)

    @property
    def measured(self) -> bool:
        return self.points >= MIN_POINTS and self.points > self.error and self.usd > 0 and self.unpriced <= UNPRICED * self.calls

    @property
    def per_point(self) -> float:
        return self.usd / self.points

    @property
    def low(self) -> float:
        return self.usd / (self.points + self.error)

    @property
    def high(self) -> float:
        return self.usd / (self.points - self.error)


# ---------------------------------------------------------------- reading

def _number(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e12 else None


def codex_readings(files: Iterable[Path]) -> Iterator[Reading]:
    for path in files:
        try:
            fh = open(path, "rb")
        except OSError:
            continue
        with fh:
            for line in fh:
                if b'"rate_limits"' not in line:
                    continue
                try:
                    row = json.loads(line)
                    ts, payload = parse_ts(row.get("timestamp")), row["payload"]
                    limits = payload.get("rate_limits")
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if payload.get("type") != "token_count" or ts is None or not isinstance(limits, dict):
                    continue
                for slot in ("primary", "secondary"):
                    w = limits.get(slot)
                    if not isinstance(w, dict):
                        continue
                    used, minutes, resets = (_number(w.get(k)) for k in ("used_percent", "window_minutes", "resets_at"))
                    if used is not None and minutes and resets:
                        yield Reading(ts, "Codex", f"{limits.get('limit_id') or 'codex'}, {limits.get('plan_type') or 'unknown'} plan", int(minutes), used, resets)


def claude_readings() -> Iterator[Reading]:
    """The readings `aimpg live` has saved from Claude Code's status line."""
    minutes = {"five_hour": 300, "seven_day": 10080}
    try:
        lines = live.limits_path().read_text().splitlines()
    except OSError:
        return
    for line in lines:
        try:
            row = json.loads(line)
            ts, used, resets = (_number(row.get(k)) for k in ("ts", "used", "resets"))
            span = minutes.get(row.get("window"))
        except (ValueError, AttributeError):
            continue
        if ts is not None and used is not None and resets and span:
            yield Reading(ts, "Claude Code", "all models", span, used, resets)


# ---------------------------------------------------------------- working it out

def _split(readings: list[Reading]) -> list[list[Reading]]:
    """One limit's readings, oldest first, cut at each reset. Readings below what the window had already reached are
    old ones from another session and are dropped, unless the fall is large and stays: then the limit was reset early."""
    out: list[list[Reading]] = []
    slack = max(900.0, readings[0].minutes * 60 * 0.01) if readings else 0.0
    for i, r in enumerate(readings):
        if not out or r.resets > out[-1][-1].resets + slack:
            out.append([r])
            continue
        if r.resets < out[-1][-1].resets - slack:
            continue  # an old reading of the window before
        top = out[-1][-1].used
        if r.used >= top:
            out[-1].append(r)
        elif r.used <= top - EARLY_RESET and i + 1 < len(readings) and readings[i + 1].used <= top - EARLY_RESET:
            out.append([r])
    return out


def windows(readings: Iterable[Reading], requests: dict[str, list[Request]]) -> list[Window]:
    """Every limit window with at least two readings, and the work done between its readings."""
    groups: dict[tuple, list[Reading]] = {}
    for r in readings:
        groups.setdefault((r.agent, r.limit, r.minutes), []).append(r)
    calls: dict[str, list[tuple[float, str, float | None]]] = {}
    for agent, reqs in requests.items():
        seen = {(q.ts, q.model, q.usage): q for q in reqs}  # a forked Codex session repeats its parent's calls
        calls[agent] = sorted((q.ts, q.model, usage_cost(q.usage, q.model)) for q in seen.values() if q.usage.ctx_len or q.usage.output)
    out = []
    for (agent, limit, minutes), rs in groups.items():
        for part in _split(sorted(set(rs), key=lambda r: (r.ts, r.used))):
            if len(part) < 2:
                continue
            w = Window(agent, limit, minutes, part[0].ts, part[-1].ts, part[-1].resets, part[0].used, part[-1].used,
                       whole=all(float(r.used).is_integer() for r in part))
            skipped = []
            for a, b in zip(part, part[1:]):
                if b.ts - a.ts > BREAK and b.used - a.used >= AWAY:
                    w.away += b.used - a.used
                    w.breaks += 1
                    skipped.append((a.ts, b.ts))
                else:
                    w.points += b.used - a.used
            for ts, model, usd in calls.get(agent, ()):
                if w.start < ts <= w.end and not any(a < ts <= b for a, b in skipped):
                    w.calls += 1
                    if usd is None:
                        w.unpriced += 1
                    else:
                        w.usd += usd
                        w.models[model] += usd
            out.append(w)
    return sorted(out, key=lambda w: w.start)


def _mix_moved(a: Window, b: Window) -> float:
    """Share of the work that was on other models in one window than in the other: 0 is the same mix, 1 entirely different."""
    return sum(abs(a.models[m] / a.usd - b.models[m] / b.usd) for m in a.models.keys() | b.models.keys()) / 2


def compare(ws: list[Window]) -> dict | None:
    """The latest measured window against the most recent earlier one with a similar mix of models."""
    good = [w for w in ws if w.measured]
    if len(good) < 2:
        return None
    now = good[-1]
    then = next((w for w in reversed(good[:-1]) if _mix_moved(w, now) <= SAME_MIX), None)
    if then is None:
        return {"now": now, "then": None, "change": None, "clear": False}
    return {"now": now, "then": then, "change": now.per_point / then.per_point - 1, "clear": now.high < then.low or now.low > then.high}


# ---------------------------------------------------------------- showing it

def span_name(minutes: int) -> str:
    return {300: "5-hour", 1440: "daily", 10080: "weekly", 43200: "30-day"}.get(minutes, f"{minutes / 1440:g}-day" if minutes >= 1440 else f"{minutes / 60:g}-hour")


def _when(w: Window) -> str:
    a, b = time.localtime(w.start), time.localtime(w.end)
    if w.minutes < 1440:
        return time.strftime("%d %b %H:%M", a)
    return time.strftime("%d %b", a) + time.strftime(" to %d %b", b)


def _usd(x: float) -> str:
    return f"${x:.3f}" if x < 0.1 else f"${x:.2f}"


def _why_not(w: Window) -> str:
    if w.unpriced > UNPRICED * w.calls:
        return "a model without a known price was used"
    if w.usd <= 0:
        return "no work on this machine between the readings"
    return f"the limit moved only {w.points:g} point{'' if w.points == 1 else 's'} here, too few to measure"


def _known(ws: list[Window]) -> list[tuple]:
    got = []
    ws = [w for w in ws if "free plan" not in w.limit]  # both concern paid plans
    for agent, a, b, what, url in KNOWN:
        lo, hi = time.mktime(time.strptime(a, "%Y-%m-%d")), time.mktime(time.strptime(b, "%Y-%m-%d")) + DAY
        if any(w.agent == agent and w.start < hi and w.end >= lo for w in ws):
            got.append((agent, a, what, url))
    return got


def _verdict(c: dict | None) -> list[str]:
    if c is None:
        return ["Not enough to compare yet: that takes two windows with at least 5 points of use each."]
    if c["then"] is None:
        return ["The models used changed too much between windows to compare them fairly."]
    then = f"in the window from {_when(c['then'])}"
    if not c["clear"]:
        return [f"No clear change: the two ranges overlap (compared with {then[3:]})."]
    return [f"1% bought {abs(c['change']):.0%} {'less' if c['change'] < 0 else 'more'} work than {then}, on a similar mix of models."]


def groups(ws: list[Window]) -> list[list[Window]]:
    got: dict[tuple, list[Window]] = {}
    for w in ws:
        got.setdefault((w.agent, w.limit, w.minutes), []).append(w)
    moved = [g for g in got.values() if any(w.points or w.away for w in g)]
    return sorted(moved, key=lambda g: (g[0].agent, g[0].limit, -g[0].minutes))


def render(ws: list[Window]) -> str:
    out = ["WHAT 1% OF YOUR LIMIT BUYS", "Work done on this machine per 1% of the limit, at API list prices.", ""]
    for g in groups(ws):
        shown = [w for w in g if w.points or w.away][-ROWS:]
        top = max((w.high for w in shown if w.measured), default=0)
        out += [f"  {g[0].agent.upper()}, {span_name(g[0].minutes)} limit  ({g[0].limit})"]
        for w in shown:
            if w.measured:
                bar = "█" * max(1, round(20 * w.per_point / top))
                out += [f"    {_when(w):<18} {_usd(w.per_point):>7}  {bar:<20}  {_usd(w.low)} to {_usd(w.high)}, from {w.points:g} points and {w.calls:,} calls"]
            else:
                out += [f"    {_when(w):<18} {'?':>7}  {_why_not(w)}"]
            if w.away:
                out += [f"    {'':<18} {'':>7}  left out: {w.away:g} points that rose during a break (another device, or a chat app)"]
        out += [""] + [f"    {line}" for line in _verdict(compare(g))] + [""]
    known = _known([w for g in groups(ws) for w in g])
    if known:
        out += ["  ANNOUNCED CHANGES IN THIS PERIOD"]
        for agent, day, what, url in known:
            out += [f"    {agent}, from {day}: {what}", f"      {url}"]
        out += [""]
    out += ["How to read this",
            "  - Less work per 1% does not prove the plan was cut. Use aimpg can't see (another computer, the chat app) looks the same.",
            "  - List prices are a stand-in for how providers weigh models against a limit. They may weigh them differently.",
            "  - The range covers rounding of the percentages, nothing else."]
    return "\n".join(out) + "\n"


NOTHING = """No limit readings with any movement in the last {days} days.
  Codex        records them by itself when you are signed in with a ChatGPT plan (not with an API key).
  Claude Code  only shows them to its status line. To save them from now on: aimpg live install
"""


def as_dict(ws: list[Window]) -> list[dict]:
    return [{"agent": w.agent, "limit": w.limit, "window": span_name(w.minutes), "from": round(w.start), "to": round(w.end), "resets": round(w.resets),
             "used_from": w.first, "used_to": w.last, "points": round(w.points, 2), "points_left_out": round(w.away, 2), "calls": w.calls,
             "usd": round(w.usd, 4), "usd_per_point": round(w.per_point, 4) if w.measured else None,
             "range": [round(w.low, 4), round(w.high, 4)] if w.measured else None,
             "models": {m: round(v / w.usd, 3) for m, v in w.models.most_common()} if w.usd else {}} for w in ws]


def evidence(ws: list[Window], version: str) -> str:
    """A table to paste into a bug report or support ticket. No prompts, paths, repo names or account details."""
    out = []
    for g in groups(ws):
        out += [f"### {g[0].agent}, {span_name(g[0].minutes)} limit ({g[0].limit})", "",
                "| Readings from | to | Limit went | Calls | Work at API list prices | Work per 1% (range) | Models by cost |", "|---|---|---|---|---|---|---|"]
        for w in [w for w in g if w.points or w.away][-ROWS:]:
            stamp = lambda t: time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t))  # noqa: E731
            per = f"{_usd(w.per_point)} ({_usd(w.low)} to {_usd(w.high)})" if w.measured else "too little to measure"
            mix = ", ".join(f"{m} {v / w.usd:.0%}" for m, v in w.models.most_common(3)) if w.usd else "–"
            moved = f"{w.first:g}% → {w.last:g}%" + (f" ({w.away:g} points during breaks left out)" if w.away else "")
            out += [f"| {stamp(w.start)} | {stamp(w.end)} | {moved} | {w.calls:,} | ${w.usd:.2f} | {per} | {mix} |"]
        out += ["", *_verdict(compare(g)), ""]
    for agent, day, what, url in _known(ws):
        out += [f"Announced change, {agent}, {day}: {what} ({url})", ""]
    return "\n".join(out + ["Method: limit readings and token counts from local logs. The range allows for percentages rounded to whole numbers. Use on other",
                            "devices or in a chat app that shares the limit is not visible here and would make 1% look as if it bought less.",
                            f"Made with [aimpg](https://github.com/kumarganduri/aimpg) {version}: `uvx aimpg limits --evidence`"]) + "\n"


def add_parser(sub) -> None:
    p = sub.add_parser("limits", help="how much work 1%% of your Codex or Claude plan limit buys, and whether that changed")
    p.add_argument("--days", type=int, default=90, help="how far back to look (default 90)")
    p.add_argument("--logs", type=Path, default=DEFAULT_ROOT, help="Claude Code projects dir")
    p.add_argument("--codex-logs", type=Path, default=None, help="Codex sessions dir (default ~/.codex/sessions)")
    p.add_argument("--evidence", type=Path, nargs="?", const=Path("limits-evidence.md"), default=None, metavar="FILE",
                   help="also write a table to paste into a bug report: no prompts, paths or repo names")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON")


def main(args, now: float | None = None) -> int:
    now = now or time.time()
    if args.days < 1:
        print("--days must be at least 1.")
        return 1
    since = now - args.days * DAY
    files = list(codex_logs.iter_files(args.codex_logs))
    readings = [r for r in [*codex_readings(files), *claude_readings()] if r.ts >= since]
    agents = {r.agent for r in readings}
    requests = {}
    if "Codex" in agents:
        requests["Codex"] = codex_logs.parse_codex(files).requests
    if "Claude Code" in agents:
        requests["Claude Code"] = parse_logs(iter_log_files(args.logs)).requests
    ws = windows(readings, requests)
    if not groups(ws):
        print(NOTHING.format(days=args.days), end="")
        return 0
    print(render(ws), end="")
    if args.json:
        args.json.write_text(json.dumps(as_dict(ws), indent=1))
    if args.evidence:
        from aimpg.cli import _version

        args.evidence.write_text(evidence(ws, _version()))
        print(f"\nWrote {args.evidence}. Read it before you paste it anywhere.")
    return 0
