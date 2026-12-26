"""`aimpg credits`: how much of a repo's work says AI helped, and did the same people keep saying it?

Month by month, the share of commits that credit an AI tool. With `--changed DATE` (the day a policy, a tool's
default setting or a contributing guide changed) it also follows the same people: those who credited AI in the
30 days before and still committed in the 30 days after. Some people always drop out, so the same test is run
at earlier dates to show what an ordinary month looks like in this repo.

A credit is a line somebody or their tool wrote. No credit does not mean no AI, and a fall in credits is not a
fall in use. Git history only: no logs, no model, nothing uploaded, and no person is ever named.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from aimpg import labels
from aimpg.repo import NotARepo, _day, _git

DAY = 86400
WINDOW = 30 * DAY
MIN_PEOPLE = 10  # fewer people than this in the before/after group: numbers are shown, with no comparison
STEP = 14 * DAY  # earlier runs of the same test are two weeks apart
MAX_EARLIER = 8
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def read(repo: str, since: float) -> list[tuple[int, str, str | None]]:
    """(when it was written, who, AI tool credited or None) for each non-merge commit of HEAD. Dependency and CI bots are
    left out. Written, not merged: a patch can wait weeks for its merge, and it is the writer's habit that is measured."""
    got = subprocess.run(["git", "-C", repo, "log", "HEAD", "--no-merges", f"--since={int(since)}", "--format=%x1e%at%x1f%aN%x1f%aE%x1f%B"],
                         capture_output=True, text=True, errors="replace")
    if got.returncode:
        raise NotARepo(got.stderr.strip().splitlines()[-1] if got.stderr.strip() else "git failed")
    rows = []
    for rec in got.stdout.split("\x1e")[1:]:
        when, name, email, body = rec.split("\x1f", 3)
        tool = labels.ai_tool(body, name, email)
        if (tool or not labels.is_other_bot(name, email)) and int(when) >= since:
            rows.append((int(when), email.lower(), tool))
    return rows


def same_people(rows: list[tuple[int, str, str | None]], start: float, end: float, window: float = WINDOW) -> dict:
    """Everyone who credited AI in the `window` before `start` and committed at all in the `window` after `end`."""
    people = defaultdict(lambda: [0, 0, 0, 0])  # commits before, of them credited, commits after, of them credited
    for when, who, tool in rows:
        if start - window <= when < start:
            people[who][0] += 1
            people[who][1] += bool(tool)
        elif end <= when < end + window:
            people[who][2] += 1
            people[who][3] += bool(tool)
    group = [p for p in people.values() if p[1] and p[2]]
    before, after = sum(p[0] for p in group), sum(p[2] for p in group)
    return {"people": len(group), "stopped": sum(not p[3] for p in group),
            "share_before": round(sum(p[1] for p in group) / before, 3) if before else None,
            "share_after": round(sum(p[3] for p in group) / after, 3) if after else None}


def earlier(rows: list[tuple[int, str, str | None]], start: float, end: float) -> list[dict]:
    """The same test at earlier dates, the last of them ending before `start`, so the change cannot have touched them."""
    if not rows:
        return []
    first, shift, out = min(r[0] for r in rows), end + WINDOW - start, []
    while len(out) < MAX_EARLIER and start - shift - WINDOW >= first:
        got = same_people(rows, start - shift, end - shift)
        if got["people"] >= MIN_PEOPLE:
            out.append(got)
        shift += STEP
    return out


def summarize(repo: str, days: int = 365, changed: tuple[float, float] | None = None, now: float | None = None) -> dict:
    _git(repo, "rev-parse", "--git-dir")
    if not _git(repo, "rev-list", "-n", "1", "--all"):
        raise NotARepo("this repo has no commits yet")
    now = now or time.time()
    rows = [r for r in read(repo, now - days * DAY) if r[0] <= now]
    months: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for when, _, tool in rows:
        m = months[time.strftime("%Y-%m", time.gmtime(when))]
        m[0] += 1
        m[1] += bool(tool)
    s = {"repo": Path(_git(repo, "rev-parse", "--absolute-git-dir")).name if _git(repo, "rev-parse", "--is-bare-repository") == "true"
         else Path(_git(repo, "rev-parse", "--show-toplevel")).name,
         "from": now - days * DAY, "to": now, "commits": len(rows), "credited": sum(bool(r[2]) for r in rows),
         "people": len({r[1] for r in rows}), "people_crediting": len({r[1] for r in rows if r[2]}),
         "tools": dict(Counter(r[2] for r in rows if r[2]).most_common()), "months": {k: v for k, v in sorted(months.items())},
         "shallow": _git(repo, "rev-parse", "--is-shallow-repository") == "true"}
    if changed:
        start, end = changed
        s["change"] = {"start": start, "end": end, "days_after": min(30, max(0, int((now - end) // DAY))),
                       **same_people(rows, start, end), "earlier": earlier(rows, start, end)}
    return s


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.0%}"


def _range(values: list[float]) -> str:
    lo, hi = f"{min(values):.0%}", f"{max(values):.0%}"
    return lo if lo == hi else f"{lo} to {hi}"


def render(s: dict) -> str:
    out = ["", f"  {s['repo']}: who says AI helped?", f"  Commits written from {_day(s['from'])} to {_day(s['to'])}", ""]
    if not s["commits"]:
        return "\n".join([*out, "  No commits in that period. Try a longer one, such as --days 1000", ""])
    out += [f"  {s['credited']:,} of {s['commits']:,} commits ({s['credited'] / s['commits']:.1%}) credit an AI tool"
            f", from {s['people_crediting']:,} of {s['people']:,} people"]
    if s["tools"]:
        from aimpg.year import TOOL_NAMES

        out += ["  " + ", ".join(f"{TOOL_NAMES.get(t, t)} {n:,}" for t, n in s["tools"].items())]
    out += [""]
    top = max(a / n for n, a in s["months"].values()) or 1
    for month, (n, a) in s["months"].items():
        bar = "█" * round(24 * a / n / top)
        out += [f"    {MONTHS[int(month[5:]) - 1]} {month[:4]}  {bar:<24} {a / n:6.1%}   {a:,} of {n:,}"]
    c = s.get("change")
    if c:
        when = _day(c["start"]) + (f" to {_day(c['end'])}" if c["end"] - c["start"] > DAY else "")
        out += ["", f"  THE SAME PEOPLE, before and after {when}"]
        if not c["people"]:
            out += ["  Nobody credited AI in the 30 days before and committed again after, so there is nothing to compare."]
        else:
            out += [f"  {c['people']:,} credited AI in the 30 days before and kept committing.",
                    f"    credited AI in none of their later commits   {c['stopped']:,} of {c['people']:,} ({c['stopped'] / c['people']:.0%})",
                    f"    share of their commits crediting AI          {_pct(c['share_before'])} before, {_pct(c['share_after'])} after"]
            if c["people"] < MIN_PEOPLE:
                out += [f"  Fewer than {MIN_PEOPLE} people: too few to say whether anything changed."]
            elif c["earlier"]:
                e = c["earlier"]
                out += [f"  An ordinary month here ({len(e)} earlier date{'s' if len(e) > 1 else ''}, same test):",
                        f"    credited AI in none of their later commits   {_range([x['stopped'] / x['people'] for x in e])}",
                        f"    change in share crediting AI                 {_points(e)}  (this time {_signed(c['share_after'] - c['share_before'])})"]
            else:
                out += ["  There is not enough earlier history to show what an ordinary month looks like here."]
            if c["days_after"] < 30:
                out += [f"  Only {c['days_after']} days have passed since, so more people may credit AI again before the 30 days are up."]
    out += ["", "  - A credit is a line somebody, or their tool, wrote. No credit does not mean no AI, and fewer credits does not mean less AI.",
            "  - Recent commits still waiting to be merged are not in this history yet."]
    if s["shallow"]:
        out += ["  - This is a shallow clone, so some history is missing. For the full picture: git fetch --unshallow"]
    return "\n".join(out) + "\n\n"


def _signed(x: float) -> str:
    return f"{100 * x:+.0f} points"


def _points(e: list[dict]) -> str:
    d = [100 * (x["share_after"] - x["share_before"]) for x in e]
    return f"{min(d):+.0f} to {max(d):+.0f} points" if len(d) > 1 else f"{d[0]:+.0f} points"


def card_svg(s: dict) -> str:
    """The share card: one bar per month and two totals. No repo name, no people, no commit messages."""
    from aimpg.card import H, W

    months = list(s["months"].items())[-12:]
    shares = [a / n for _, (n, a) in months]
    top = max(shares) or 1
    bars = ""
    for i, ((month, _), share) in enumerate(zip(months, shares)):
        x, h = 72 + i * 88.9, 190 * share / top
        bars += (f'<rect x="{x:.1f}" y="{510 - max(h, 2):.1f}" width="66" height="{max(h, 2):.1f}" rx="4" fill="{"#f0ad3a" if h else "#3b6b65"}"/>'
                 f'<text x="{x + 33:.1f}" y="{500 - h:.1f}" class="m" text-anchor="middle">{_small(share)}</text>'
                 f'<text x="{x + 33:.1f}" y="538" class="m" text-anchor="middle">{MONTHS[int(month[5:]) - 1]}</text>')
    c, last = s.get("change"), ""
    if c and c["people"] >= MIN_PEOPLE:  # only with enough people to compare
        last = f"after a rule change on {_day(c['start'])}: {_pct(c['share_before'])} to {_pct(c['share_after'])} of the same people's commits"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<style>
.bg{{fill:#10292a}} .m{{font:500 18px "IBM Plex Mono",Menlo,monospace;fill:#9fb9b2}}
.eyebrow{{font:600 22px "IBM Plex Mono",Menlo,monospace;fill:#f0ad3a;letter-spacing:3px}}
.big{{font:800 120px "Archivo","Helvetica Neue",Arial,sans-serif;fill:#ffffff}}
.biglabel{{font:500 28px "IBM Plex Sans",Helvetica,Arial,sans-serif;fill:#e2ece8}}
.foot{{font:500 20px "IBM Plex Mono",Menlo,monospace;fill:#9fb9b2}}
</style>
<rect class="bg" width="{W}" height="{H}"/>
<rect x="0" y="0" width="{W}" height="8" fill="#f0ad3a"/>
<text x="72" y="72" class="eyebrow">WHO SAYS AI HELPED?</text>
<text x="66" y="188" class="big">{_small(s["credited"] / s["commits"])}</text>
<text x="72" y="234" class="biglabel">of our commits say an AI tool helped ({s["credited"]:,} of {s["commits"]:,})</text>
<text x="72" y="270" class="foot">{last}</text>
{bars}
<text x="72" y="596" class="foot">from git history, share of commits per month</text>
<text x="1128" y="596" class="foot" text-anchor="end">see yours: uvx aimpg credits</text>
</svg>
'''


def _small(share: float) -> str:
    """7%, 0.4%, 0%: a small share is not rounded away to nothing, and 99.8% is not rounded up to all."""
    if 0 < share < 0.01:
        return f"{max(share, 0.001):.1%}"
    return "99%" if 0.99 < share < 1 else f"{share:.0%}"


def parse_change(text: str) -> tuple[float, float]:
    """"2026-10-09", or "2026-10-09..2026-10-21" for a change that took a while to land."""
    a, _, b = text.partition("..")
    start, end = (datetime.strptime(x.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() for x in (a, b or a))
    if end < start:
        raise ValueError("the end date is before the start date")
    return start, end


def add_parser(sub) -> None:
    p = sub.add_parser("credits", help="in any git repo: how many commits say AI helped, and did a rule change alter that?")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="the repo (default: current folder)")
    p.add_argument("--changed", metavar="DATE", default=None,
                   help="the day a rule or setting changed (2026-10-09, or 2026-10-09..2026-10-21): compare the same people before and after")
    p.add_argument("--days", type=int, default=365, help="how far back to read (default 365)")
    p.add_argument("--share", type=Path, nargs="?", const=Path("aimpg-credits.svg"), default=None, metavar="FILE",
                   help="also write a share card (SVG, plus PNG where possible): totals only, no repo name or people")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON")


def main(args, now: float | None = None) -> int:
    now = now or time.time()
    if args.days < 1:
        print("--days must be at least 1.")
        return 1
    try:
        changed = parse_change(args.changed) if args.changed else None
    except ValueError:
        print(f"Can't read the date {args.changed!r}. Write it as 2026-10-09, or 2026-10-09..2026-10-21 for a change that took a while.")
        return 1
    if changed and changed[1] > now:
        print("That date is in the future.")
        return 1
    if changed and changed[0] - WINDOW < now - args.days * DAY:
        print(f"That change is too far back for --days {args.days}. Try --days {int((now - changed[0]) // DAY) + 200}")
        return 1
    try:
        s = summarize(str(args.path), args.days, changed, now)
    except NotARepo as exc:
        print(f"Can't read git history in {args.path}: {exc}")
        return 1
    print(render(s), end="")
    if args.json:
        args.json.write_text(json.dumps(s, indent=1))
    if args.share and s["commits"]:
        from aimpg import card

        svg = args.share.with_suffix(".svg")
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(card_svg(s))
        try:
            png = card.to_png(svg)
        except Exception as exc:  # the card itself is written; a renderer problem must not hide it
            print(f"(Couldn't render the PNG: {exc}; the SVG is still written.)")
            png = None
        print(f"Share card: {png or svg} (totals only: no repo name, people or commit messages)")
    return 0
