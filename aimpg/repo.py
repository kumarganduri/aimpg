"""`aimpg repo`: in one git repo, do the commits that carry an AI tool's label last as long as the rest?

No logs are needed and no model is called: everything is read from git history (aimpg.labels). It is the
comparison of the field study in docs/study/ai-labels, on one repo. One repo is a small sample, so the
numbers are shown without a verdict of significance.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections import Counter
from pathlib import Path

from aimpg import labels

DAY = 86400
MIN_EACH = 30  # fewer commits than this in either group: the rates are shown, the comparison is not
STUDY_URL = "https://github.com/kumarganduri/aimpg/blob/main/docs/study/ai-labels/results/RESULTS.md"


class NotARepo(Exception):
    pass


def _git(repo: str, *args: str) -> str:
    got = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if got.returncode != 0:
        raise NotARepo(got.stderr.strip().splitlines()[-1] if got.stderr.strip() else "git failed")
    return got.stdout.strip()


def _group(rows: list[dict]) -> dict:
    return {"commits": len(rows), "reworked": sum(map(labels.reworked, rows)), "reverted": sum(bool(r["reverted"]) for r in rows),
            "median_added": sorted(r["added"] for r in rows)[len(rows) // 2] if rows else None}


def summarize(repo: str, days: int = 365, now: float | None = None) -> dict:
    """The numbers `aimpg repo` prints. Code commits made in the last `days` days and at least 30 days ago."""
    now = time.time() if now is None else now
    top = _git(repo, "rev-parse", "--show-toplevel")
    if not _git(top, "rev-list", "-n", "1", "--all"):
        raise NotARepo("this repo has no commits yet")
    since = now - days * DAY
    got = labels.analyze(top, since, now)
    code = [r for r in got["rows"] if r["code"]]
    ai = [r for r in code if r["tool"] is not None]
    other = [r for r in code if r["tool"] is None]
    enough = len(ai) >= MIN_EACH and len(other) >= MIN_EACH
    sizes = []
    for label, lo, hi in labels.SIZE_BANDS:
        sizes.append({"size": label, "labelled": _group([r for r in ai if lo <= r["added"] <= hi]), "other": _group([r for r in other if lo <= r["added"] <= hi])})
    return {"repo": Path(top).name, "from": since, "to": now - 30 * DAY, "days": days,
            "shallow": _git(top, "rev-parse", "--is-shallow-repository") == "true",
            "commits_read": got["commits_read"], "bots_left_out": got["bots_left_out"],
            "tools": dict(Counter(r["tool"] for r in ai).most_common()),
            "labelled": _group(ai), "other": _group(other), "by_size": sizes,
            "ratio": labels.risk_ratio({top: code}) if enough else None, "enough": enough}


def _day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _rate(group: dict, key: str = "reworked") -> str:
    n = group["commits"]
    return f"{group[key] / n:6.1%}   ({group[key]:,} of {n:,})" if n else "     —   (no commits)"


def render(s: dict) -> str:
    ai, other = s["labelled"], s["other"]
    total = ai["commits"] + other["commits"]
    out = [f"AI-LABELLED COMMITS IN {s['repo']}",
           f"Code commits from {_day(s['from'])} to {_day(s['to'])}. Newer ones are too new to judge.", ""]
    if not total:
        out += [f"No code commits in that period. Try a longer one: aimpg repo --days {s['days'] * 2}", ""]
        return "\n".join(out)
    tools = ", ".join(f"{tool} {n:,}" for tool, n in s["tools"].items())
    shallow = ["  - This is a shallow clone, so some history is missing. For the full picture: git fetch --unshallow"] if s["shallow"] else []
    if not other["commits"]:  # one group only: show how it fared, with no empty "Other" column
        bots = f" ({s['bots_left_out']:,} dependency and CI bot commits were left out.)" if s["bots_left_out"] else ""
        out += [f"  Every code commit here carries an AI tool's label: {ai['commits']:,}   ({tools})",
                f"  There are no other commits to compare them with, so this shows how the labelled ones fared.{bots}", "",
                "  REWORKED WITHIN 30 DAYS  (later commits deleted 30% or more of the lines the commit added)",
                f"    {_rate(ai).strip()}", "", "  BY SIZE OF COMMIT (lines added)"]
        out += [f"    {band['size']:<22}{_rate(band['labelled'])}" for band in s["by_size"]]
        out += ["", f"  REVERTED OUTRIGHT   {ai['reverted']:,} of {ai['commits']:,}", "",
                "How to read this",
                "  - \"Reworked\" is not \"wrong\". Deleting lines can be normal iteration.",
                "  - For scale: across 60 popular open-source projects, 23.7% of AI-labelled commits were reworked within",
                "    30 days. Rates differ a lot from repo to repo, so this is a rough yardstick, not a target.",
                f"    {STUDY_URL}", *shallow]
        return "\n".join(out) + "\n"
    out += [f"  AI-labelled   {ai['commits']:>7,}   {ai['commits'] / total:4.0%} of code commits" + (f"   ({tools})" if tools else ""),
            f"  Other         {other['commits']:>7,}" + (f"   ({s['bots_left_out']:,} dependency and CI bot commits left out)" if s["bots_left_out"] else ""), ""]
    if not ai["commits"]:
        out += ["No commit in that period carries an AI tool's label (a Co-Authored-By or Assisted-by line naming",
                "a tool, Claude Code's \"Generated with\" line, or an agent as the author). That does not mean no AI",
                "was used: many people use these tools without a label.", ""]
        return "\n".join(out)
    out += ["  REWORKED WITHIN 30 DAYS  (later commits deleted 30% or more of the lines the commit added)",
            f"    AI-labelled   {_rate(ai)}", f"    Other         {_rate(other)}"]
    if s["enough"] and s["ratio"] is not None:
        r = s["ratio"]
        word = "about as often as" if 0.8 <= r <= 1.25 else "less often than" if r < 0.8 else "more often than"
        out += [f"    Comparing commits of the same size, AI-labelled commits were reworked {r:.2f} times as often:", f"    {word} the others."]
    elif s["enough"]:
        out += ["    No other commit was reworked, so there is no ratio to give."]
    else:
        out += [f"    Too few commits to compare the two groups (at least {MIN_EACH} of each are needed)."]
    out += ["", "  BY SIZE OF COMMIT (lines added)       AI-labelled               Other"]
    for band in s["by_size"]:
        out.append(f"    {band['size']:<28}  {_rate(band['labelled']):<24}  {_rate(band['other'])}")
    out += ["", f"  REVERTED OUTRIGHT   AI-labelled {ai['reverted']:,} of {ai['commits']:,}   |   other {other['reverted']:,} of {other['commits']:,}", "",
            "How to read this",
            "  - One repo is a small sample. A gap between the two rates can be chance, more so with few commits.",
            "  - Labels undercount AI use: unlabelled AI work sits in \"other\", which pulls the two rates together.",
            "  - \"Reworked\" is not \"wrong\". Deleting lines can be normal iteration.",
            "  - For scale: across 60 popular open-source projects the figure was 0.93 times as often.",
            f"    {STUDY_URL}", *shallow]
    return "\n".join(out) + "\n"


def add_parser(sub) -> None:
    p = sub.add_parser("repo", help="in any git repo: do commits labelled as AI-written last as long as the rest? (no logs needed)")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="the repo (default: current folder)")
    p.add_argument("--days", type=int, default=365, help="how far back to read (default 365)")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON")


def main(args) -> int:
    if args.days <= 30:
        print("--days must be more than 30: a commit is judged 30 days after it was made.")
        return 1
    try:
        summary = summarize(str(args.path), args.days)
    except NotARepo as exc:
        print(f"Can't read git history in {args.path}: {exc}")
        return 1
    print(render(summary), end="")
    if args.json:
        args.json.write_text(json.dumps(summary, indent=1))
    return 0
