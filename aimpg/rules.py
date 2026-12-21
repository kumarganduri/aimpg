"""`aimpg rules`: did changing the AI instructions file change how long the AI's work lasts?

Repos keep standing instructions for coding agents in files such as CLAUDE.md, AGENTS.md or .cursorrules.
This reads when those files changed (from git history), cuts the repo's history into periods at the
biggest changes, and shows for each period how many commits were reworked within 30 days. AI-labelled
commits are the ones the instructions are for; the other commits are shown beside them, because when
both groups move together the cause is the project, not the file.

No logs are needed and no model is called. It is a before/after comparison on one repo, not an experiment:
it can show that something changed, not why.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from aimpg import labels
from aimpg.repo import NotARepo, _day, _git

DAY = 86400
MIN_SIDE = 20  # fewer AI-labelled commits than this on either side: the rates are shown, no reading is offered
MIN_LINES = 10  # a change of fewer lines (added + removed, in one day) cannot start a new period
MAX_CUTS = 6  # at most this many changes start a new period
# Where agents read standing instructions. Nested copies count (a CLAUDE.md in a subfolder).
PATHSPECS = (":(glob)**/CLAUDE.md", ":(glob)**/CLAUDE.local.md", ":(glob)**/AGENTS.md", ":(glob)**/GEMINI.md", ".cursorrules",
             ":(glob).cursor/rules/**", ".github/copilot-instructions.md", ":(glob).github/instructions/**", ".windsurfrules",
             ".clinerules", ":(glob).clinerules/**")


def changes(repo: str, since: float) -> list[dict]:
    """One entry per day (UTC) on which an instructions file changed since `since`, oldest first:
    the time of that day's first change, lines added and removed, and the files touched."""
    out = _git(repo, "log", "HEAD", "--no-merges", f"--since={int(since)}", "--format=%x1e%ct", "--numstat", "--", *PATHSPECS)
    days: dict[str, dict] = {}
    for rec in out.split("\x1e"):
        head, _, stat = rec.strip().partition("\n")
        if not head.strip().isdigit():
            continue
        ts = float(head)
        d = days.setdefault(_day(ts), {"ts": ts, "added": 0, "removed": 0, "files": set()})
        d["ts"] = min(d["ts"], ts)
        for line in stat.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                d["added"] += int(parts[0]) if parts[0].isdigit() else 0
                d["removed"] += int(parts[1]) if parts[1].isdigit() else 0
                d["files"].add(parts[2])
    return sorted(({**d, "files": sorted(d["files"])} for d in days.values()), key=lambda d: d["ts"])


def first_added(repo: str) -> float | None:
    """When the repo first got any instructions file, over its whole history."""
    out = _git(repo, "log", "HEAD", "--diff-filter=A", "--format=%ct", "--", *PATHSPECS)
    return float(out.split()[-1]) if out.split() else None


def _group(rows: list[dict]) -> dict:
    return {"commits": len(rows), "reworked": sum(map(labels.reworked, rows))}


def _cuts(candidates: list[dict], ai_times: list[float], since: float, until: float, first: float | None) -> list[dict]:
    """The changes that start a new period: the first file if it is among them, then the biggest changes
    first, each kept only if it leaves at least MIN_SIDE AI-labelled commits in the period on either side
    of it. So every period has enough commits to show a rate, and a busy file does not make 30 periods."""
    import bisect

    def count(lo: float, hi: float) -> int:
        return bisect.bisect_left(ai_times, hi) - bisect.bisect_left(ai_times, lo)

    chosen: list[dict] = []
    order = sorted(candidates, key=lambda c: (not (first is not None and abs(c["ts"] - first) < DAY), -(c["added"] + c["removed"])))
    for c in order:
        if len(chosen) >= MAX_CUTS:
            break
        edges = [since, *sorted(x["ts"] for x in chosen), until]
        i = bisect.bisect_right(edges, c["ts"])
        if count(edges[i - 1], c["ts"]) >= MIN_SIDE and count(c["ts"], edges[i]) >= MIN_SIDE:
            chosen.append(c)
    return sorted(chosen, key=lambda c: c["ts"])


def _both(rows: list[dict], lo: float, hi: float) -> dict:
    """AI-labelled and other code commits made in [lo, hi)."""
    inside = [r for r in rows if lo <= r["ts"] < hi]
    return {"labelled": _group([r for r in inside if r["tool"] is not None]), "other": _group([r for r in inside if r["tool"] is None])}


def summarize(repo: str, days: int = 365, min_lines: int = MIN_LINES, now: float | None = None) -> dict:
    """The numbers `aimpg rules` prints. Code commits made in the last `days` days and at least 30 days ago,
    in periods that start at the biggest changes to the instruction files (see _cuts)."""
    now = time.time() if now is None else now
    top = _git(repo, "rev-parse", "--show-toplevel")
    if not _git(top, "rev-list", "-n", "1", "--all"):
        raise NotARepo("this repo has no commits yet")
    since, judged_to = now - days * DAY, now - 30 * DAY
    rows = [r for r in labels.analyze(top, since, now)["rows"] if r["code"]]
    all_changes = changes(top, since)
    first = first_added(top)
    cuts = _cuts([c for c in all_changes if c["added"] + c["removed"] >= min_lines and c["ts"] < judged_to],
                 sorted(r["ts"] for r in rows if r["tool"] is not None), since, judged_to, first)
    periods = []
    for change, start, end in zip([None, *cuts], [since, *(c["ts"] for c in cuts)], [*(c["ts"] for c in cuts), judged_to]):
        periods.append({"from": start, "to": end, "has_file": first is not None and first < end,
                        "change": change and {"day": _day(change["ts"]), "added": change["added"], "removed": change["removed"],
                                              "files": change["files"], "first": first is not None and abs(change["ts"] - first) < DAY},
                        **_both(rows, start, end)})
    out = {"repo": Path(top).name, "from": since, "to": judged_to, "days": days, "min_lines": min_lines,
           "shallow": _git(top, "rev-parse", "--is-shallow-repository") == "true",
           "files": sorted({f for c in all_changes for f in c["files"]}), "first_added": first,
           "changed_days": len(all_changes), "changes_inside": sum(c["ts"] < judged_to for c in all_changes) - len(cuts),
           "too_new_changes": sum(c["ts"] >= judged_to for c in all_changes),
           "labelled_commits": sum(r["tool"] is not None for r in rows), "other_commits": sum(r["tool"] is None for r in rows),
           "periods": periods, "first": None}
    if first is not None and since < first < judged_to:
        out["first"] = {"before": _both(rows, since, first), "after": _both(rows, first, judged_to)}
    return out


def _rate(g: dict) -> str:
    return f"{g['reworked'] / g['commits']:.1%} ({g['reworked']:,} of {g['commits']:,})" if g["commits"] else "—"


def _reading(first: dict) -> list[str]:
    """One plain reading of before/after the first file, when there are enough commits to offer one."""
    ai = [first["before"]["labelled"], first["after"]["labelled"]]
    other = [first["before"]["other"], first["after"]["other"]]
    if min(g["commits"] for g in ai) < MIN_SIDE:
        return [f"    Too few AI-labelled commits on one side to read anything into this (at least {MIN_SIDE} each are needed)."]
    rate = lambda g: g["reworked"] / g["commits"]  # noqa: E731
    say = lambda x: "unchanged" if abs(x) < 0.05 else f"{abs(x):.1f} points {'lower' if x < 0 else 'higher'}"  # noqa: E731
    moved = (rate(ai[1]) - rate(ai[0])) * 100
    line = f"    AI-labelled commits: {say(moved)} after the file was added."
    if min(g["commits"] for g in other) < MIN_SIDE:
        return [line, "    There are too few other commits to tell whether the whole project moved the same way."]
    drift = (rate(other[1]) - rate(other[0])) * 100
    line += f" Other commits: {say(drift)}."
    if abs(moved - drift) < 3:
        return [line, "    Both groups moved about the same, so this looks like the project changing, not the file."]
    return [line, f"    Compared with the other commits, AI-labelled ones moved {abs(moved - drift):.1f} points {'down' if moved < drift else 'up'}."]


def render(s: dict) -> str:
    out = [f"AI INSTRUCTION FILES IN {s['repo']}   (CLAUDE.md, AGENTS.md, .cursorrules and similar)",
           f"Code commits from {_day(s['from'])} to {_day(s['to'])}. Newer ones are too new to judge.", ""]
    if s["first_added"] is None:
        out += ["This repo has never had an instructions file for coding agents, so there is nothing to compare.", ""]
        return "\n".join(out)
    if not s["labelled_commits"]:
        out += ["No code commit in that period carries an AI tool's label, so there is no AI work to compare",
                "before and after a change. (Many people use these tools without a label.)", ""]
        return "\n".join(out)
    others = s["other_commits"] > 0
    files = f"   ({', '.join(s['files'][:4])}{' …' if len(s['files']) > 4 else ''})" if s["files"] else ""
    out += [f"  First instructions file added   {'unknown (shallow clone)' if s['shallow'] else _day(s['first_added'])}",
            f"  Changed in this period on       {s['changed_days']:,} days{files}",
            f"  Code commits read               {s['labelled_commits']:,} AI-labelled, {s['other_commits']:,} other", "",
            "  \"Reworked\" below: within 30 days, later commits deleted 30% or more of the lines the commit added.", ""]
    if s["first"] and (s["first"]["before"]["labelled"]["commits"] or s["first"]["before"]["other"]["commits"]):
        before, after = s["first"]["before"], s["first"]["after"]
        out += ["  BEFORE AND AFTER THE FIRST INSTRUCTIONS FILE      Before                   After",
                f"    AI-labelled, reworked                           {_rate(before['labelled']):<24} {_rate(after['labelled'])}"]
        out += [f"    Other, reworked                                 {_rate(before['other']):<24} {_rate(after['other'])}"] if others else []
        out += [*_reading(s["first"]), ""]
    elif s["first"]:
        out += ["  The first file was added before any code commit of this period, so there is no \"before\" to compare with.", ""]
    else:
        out += ["  The first file was added before this period, so there is no \"before\" to compare with."
                + (f" Try: aimpg rules --days {s['days'] * 2}" if not s["shallow"] else ""), ""]
    shown = [p for p in s["periods"] if p["labelled"]["commits"] or p["other"]["commits"] or p["change"]]
    if len(shown) == 1:
        p = shown[0]
        out += ["  No change to the files in this period splits the commits into two groups big enough to compare",
                f"  (at least {MIN_SIDE} AI-labelled commits before it and after it). All of them together:",
                f"    AI-labelled, reworked   {_rate(p['labelled'])}"] + ([f"    Other, reworked         {_rate(p['other'])}"] if others else []) + [""]
    if len(shown) > 1:
        out += ["  PERIOD BY PERIOD  (a new period starts at each of the biggest changes to the files)",
                f"    {'Period':<26}{'Change that starts it':<24}{'AI-labelled, reworked':<24}" + ("Other, reworked" if others else "")]
        for p in shown:
            c = p["change"]
            if c is not None:
                what = f"+{c['added']} −{c['removed']}" + (" first file" if c["first"] else "")
            elif not p["has_file"]:
                what = "no instructions file"
            elif not s["shallow"] and s["first_added"] > p["from"]:
                what = f"file added {_day(s['first_added'])}"
            else:
                what = "(file as it already was)"
            out += [f"    {_day(p['from'])} to {_day(p['to'])}  {what:<24}{_rate(p['labelled']):<24}" + (_rate(p["other"]) if others else "")]
        notes = []
        if s["changes_inside"]:
            notes.append(f"    {s['changes_inside']:,} other changes fall inside these periods: they were smaller, or had fewer than {MIN_SIDE} AI-labelled")
            notes.append("    commits on one side, which is too few to show as a period.")
        if s["too_new_changes"]:
            notes.append(f"    {s['too_new_changes']:,} recent changes are not shown: the commits after them are too new to judge.")
        out += notes
        out += [""]
    out += ["How to read this",
            "  - This is a before/after comparison, not an experiment. Other things changed too: the work, the people,",
            "    the tools and their versions." + (" The \"other\" column shows how much the project moved by itself." if others else ""),
            "  - One repo is a small sample. With a few dozen commits in a period, a gap of several points can be chance.",
            "  - A young repo is reworked a lot whatever its instructions say, so early periods often look worse.",
            "  - \"Reworked\" is not \"wrong\". Deleting lines can be normal iteration.",
            "  - Labels undercount AI use: unlabelled AI work sits in \"other\"." if others else
            "  - Every code commit here is AI-labelled, so there are no other commits to show how the project itself moved."]
    if s["shallow"]:
        out += ["  - This is a shallow clone, so some history is missing. For the full picture: git fetch --unshallow"]
    return "\n".join(out) + "\n"


def add_parser(sub) -> None:
    p = sub.add_parser("rules", help="in any git repo: did changing CLAUDE.md / AGENTS.md change how long AI-labelled commits last?")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="the repo (default: current folder)")
    p.add_argument("--days", type=int, default=365, help="how far back to read (default 365)")
    p.add_argument("--min-lines", type=int, default=MIN_LINES, help=f"smallest change, in lines, that can start a new period (default {MIN_LINES})")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON")


def main(args) -> int:
    if args.days <= 30 or args.min_lines < 1:
        print("--days must be more than 30 (a commit is judged 30 days after it was made), and --min-lines at least 1.")
        return 1
    try:
        summary = summarize(str(args.path), args.days, args.min_lines)
    except NotARepo as exc:
        print(f"Can't read git history in {args.path}: {exc}")
        return 1
    print(render(summary), end="")
    if args.json:
        args.json.write_text(json.dumps(summary, indent=1))
    return 0
