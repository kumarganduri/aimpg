"""`aimpg year`: your year of coding with AI, from git history alone.

Point it at one repo or at a folder of repos. It reads the commits you made in the year and shows how many
carry an AI tool's label month by month, how much of the code you added is still there, how often work was
reworked within 30 days, and a few firsts and mosts. `--share` writes a card with counts only.

No logs are needed, no model is called and nothing is uploaded. Email addresses are used to find your
commits and are never printed or saved.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from aimpg import gitkept, labels
from aimpg.durable import REWORK_SHARE
from aimpg.gone import Moves

DAY = 86400
DEPTH = 3  # how many folders deep repos are looked for
MIN_RATE = 20  # fewer judged commits than this in a group: its rework rate is not shown
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
TOOL_NAMES = {"claude": "Claude", "copilot": "Copilot", "cursor": "Cursor", "codex": "Codex", "gemini": "Gemini", "devin": "Devin", "aider": "Aider",
              "openhands": "OpenHands", "jules": "Jules", "windsurf": "Windsurf", "cline": "Cline", "opencode": "OpenCode", "amp": "Amp",
              "capy": "Capy", "antigravity": "Antigravity", "warp": "Warp", "junie": "Junie", "droid": "Factory Droid"}
_SKIP_DIRS = {"node_modules", "Library", "Applications", "vendor", "venv", "site-packages", "target", "dist", "build"}
# Code nobody typed: copied-in libraries and build output would drown the line counts
_NOT_WRITTEN = re.compile(r"(^|/)(vendor|vendored|third_party|node_modules|dist|build|generated|__generated__|Pods)/|\.min\.(js|css)$|\.(pb\.go|g\.dart)$"
                          r"|_pb2(_grpc)?\.py$|\.ipynb$", re.I)


def find_repos(paths: list[Path], depth: int = DEPTH) -> list[str]:
    """The git repos at `paths`: the repo a path is in, or else the repos up to `depth` folders below it.
    Worktrees and submodules (where .git is a file) are left out: their commits belong to another repo."""
    found: list[str] = []
    for path in paths:
        path = path.expanduser()
        root = gitkept.repo_root(str(path)) if path.is_dir() else None
        if root:
            found.append(root)
            continue
        level = [path]
        for _ in range(depth):
            below = []
            for folder in level:
                try:
                    entries = sorted(e.path for e in os.scandir(folder) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")
                                     and e.name not in _SKIP_DIRS)
                except OSError:
                    continue
                for e in entries:
                    (found if os.path.isdir(os.path.join(e, ".git")) else below).append(e)
            level = [Path(b) for b in below]
    return list(dict.fromkeys(os.path.realpath(f) for f in found))


def _config(repo: str, key: str) -> str:
    return subprocess.run(["git", "-C", repo, "config", key], capture_output=True, text=True).stdout.strip().lower()


def _is_mine(repo: str, authors: list[str]):
    """Is a commit yours? Same email or same name as git is set up with in that repo, or one given with --author."""
    who = {w for w in (_config(repo, "user.email"), _config(repo, "user.name"), *(a.lower() for a in authors)) if w}
    return lambda name, email: name.lower() in who or email.lower() in who


def _sweep(commits: list, mine: set[str]) -> dict[str, dict]:
    """sha -> {added, gone, gone30} for the commits in `mine`: how many code lines each added, how many of them
    any later commit deleted, and how many within 30 days. One pass, oldest commit first, over where every
    line is now; lines moved to another file are followed there (see aimpg/gone.py)."""
    moves = Moves()
    at: dict[str, dict[str, set[str]]] = {}
    out: dict[str, dict] = {}
    born: dict[str, float] = {}
    for c in commits:
        landed = []
        for path in [p for p in c.removed if p in at]:
            for line in at[path].keys() & c.removed[path]:
                shas = {s for s in at[path][line] if born[s] < c.ts}
                if not shas:
                    continue
                at[path][line] -= shas
                if not at[path][line]:
                    del at[path][line]
                to = moves.target(c, path, line)
                if to is not None:
                    landed.append((to, line, shas))
                    continue
                for s in shas:
                    out[s]["gone"] += 1
                    out[s]["gone30"] += c.ts - born[s] <= 30 * DAY
        for to, line, shas in landed:
            at.setdefault(to, {}).setdefault(line, set()).update(shas)
        if c.sha in mine:
            born[c.sha] = c.ts
            written = {p: v for p, v in c.added.items() if v and not labels.NOT_CODE.search(p) and not _NOT_WRITTEN.search(p)}
            out[c.sha] = {"added": sum(map(len, written.values())), "gone": 0, "gone30": 0}
            for p, lines in written.items():
                here = at.setdefault(p, {})
                for line in lines:
                    here.setdefault(line, set()).add(c.sha)
    return out


def _cut_off(repo: str) -> set[str]:
    """In a shallow clone, the commits where history was cut: git shows them as adding every file of the project."""
    try:
        path = gitkept._git(repo, "rev-parse", "--git-path", "shallow").strip()
        return set((Path(repo) / path).read_text().split())
    except (OSError, gitkept.GitError):
        return set()


def read_repo(repo: str, start: float, end: float, authors: list[str], everyone: bool = False) -> list[dict]:
    """One row per commit you made on the repo's main branch in the year from `start` to `end`, on the author's clock."""
    year, start, end = datetime.fromtimestamp(start).year, start - 2 * DAY, end + 2 * DAY  # clocks differ by up to 26 hours
    ref, _ = gitkept.default_ref(repo)
    msgs = labels.messages(repo, start, ref)
    is_mine = _is_mine(repo, authors)
    tools = {}
    for sha, (name, email, body) in msgs.items():
        tool = labels.ai_tool(body, name, email)
        if is_mine(name, email) or (everyone and (tool or not labels.is_other_bot(name, email))):
            tools[sha] = tool
    if not tools:
        return []
    commits = gitkept.load_commits(repo, start, refs=[ref], reflog=False)[::-1]  # git lists newest first
    commits = sorted((c for c in commits if c.sha in msgs), key=lambda c: c.ts)
    cut = _cut_off(repo)
    inside = {c.sha for c in commits if c.sha in tools and start <= c.ts < end and c.sha not in cut}
    offsets = _offsets(repo, start, ref)
    inside = {c.sha for c in commits if c.sha in inside and _local({"ts": c.ts, "offset": offsets.get(c.sha)}).year == year}
    lines = _sweep(commits, inside)
    return [{"repo": Path(repo).name, "sha": c.sha, "ts": c.ts, "offset": offsets.get(c.sha), "tool": tools[c.sha], "subject": c.subject, **lines[c.sha]} for c in commits if c.sha in inside]


def _offsets(repo: str, start: float, ref: str) -> dict[str, int]:
    """sha -> the author's own UTC offset in seconds. A commit made at 9 in the evening in Lima was made in the evening,
    wherever the person running this is."""
    out = subprocess.run(["git", "-C", repo, "log", ref, "--no-merges", f"--since={int(start)}", "--format=%H %ad", "--date=format:%z"],
                         capture_output=True, text=True).stdout
    got = {}
    for line in out.splitlines():
        sha, _, z = line.partition(" ")
        if re.fullmatch(r"[+-]\d{4}", z):
            got[sha] = (1 if z[0] == "+" else -1) * (int(z[1:3]) * 3600 + int(z[3:]) * 60)
    return got


def _local(row: dict) -> datetime:
    """When the commit was made, on the author's clock."""
    offset = row.get("offset")
    return datetime.fromtimestamp(row["ts"]) if offset is None else datetime(1970, 1, 1) + timedelta(seconds=row["ts"] + offset)


def _streak(days: list[date]) -> tuple[int, date | None]:
    """The longest run of days in a row with a commit, and its first day."""
    best, best_from, run = 0, None, 0
    for i, d in enumerate(days):
        run = run + 1 if i and d - days[i - 1] == timedelta(days=1) else 1
        if run > best:
            best, best_from = run, d - timedelta(days=run - 1)
    return best, best_from


def _lines(rows: list[dict]) -> dict:
    added = sum(r["added"] for r in rows)
    return {"added": added, "standing": added - sum(r["gone"] for r in rows)}


def summarize(rows: list[dict], year: int, now: float) -> dict:
    """The numbers `aimpg year` prints, from the rows of every repo. The same commit in two clones counts once."""
    rows = sorted({r["sha"]: r for r in rows}.values(), key=lambda r: r["ts"])
    code = [r for r in rows if r["added"]]
    ai = [r for r in code if r["tool"]]
    when = [_local(r) for r in rows]
    months = [{"month": m, "code": 0, "labelled": 0} for m in MONTHS]
    for r in code:
        m = months[_local(r).month - 1]
        m["code"] += 1
        m["labelled"] += r["tool"] is not None
    per_day = Counter(d.date() for d in when)
    streak, streak_from = _streak(sorted(per_day))
    busiest = max(per_day.items(), key=lambda kv: (kv[1], kv[0])) if per_day else None
    judged = [r for r in code if r["ts"] <= now - 30 * DAY]
    rework = {}
    for name, group in (("labelled", [r for r in judged if r["tool"]]), ("other", [r for r in judged if not r["tool"]])):
        rework[name] = {"commits": len(group), "reworked": sum(r["gone30"] / r["added"] >= REWORK_SHARE for r in group)}
    repos = []
    for name in dict.fromkeys(r["repo"] for r in rows):
        mine = [r for r in code if r["repo"] == name]
        repos.append({"repo": name, "commits": sum(r["repo"] == name for r in rows), "code": len(mine), "labelled": sum(r["tool"] is not None for r in mine), **_lines(mine)})
    first = next((r for r in rows if r["tool"]), None)
    lasting = max(code, key=lambda r: r["added"] - r["gone"], default=None)
    pick = lambda r: r and {"repo": r["repo"], "day": _local(r).date().isoformat(), "subject": r["subject"], "sha": r["sha"]}  # noqa: E731
    return {"year": year, "so_far": now < _start(year + 1), "to": datetime.fromtimestamp(min(now, _start(year + 1) - 1)).date().isoformat(),
            "commits": len(rows), "code_commits": len(code), "labelled": len(ai), "active_days": len(per_day),
            "tools": dict(Counter(r["tool"] for r in ai).most_common()), "months": months, "lines": _lines(code), "rework": rework,
            "streak": streak, "streak_from": streak_from and streak_from.isoformat(),
            "busiest": busiest and {"day": busiest[0].isoformat(), "commits": busiest[1]},
            "night": sum(d.hour < 5 for d in when), "weekend": sum(d.weekday() >= 5 for d in when),
            "first_labelled": pick(first), "lasting": lasting and {**pick(lasting), "standing": lasting["added"] - lasting["gone"], "added": lasting["added"]},
            "repos": sorted(repos, key=lambda r: (-r["commits"], r["repo"]))}


def _start(year: int) -> float:
    return datetime(year, 1, 1).timestamp()


def spend(rows: list[dict]) -> dict | None:
    """What aimpg's own history says these commits cost, if it has recorded any of them."""
    from aimpg import ledger

    known = {rec["sha"]: rec["usd"] for rec in ledger.load().values()}
    got = [known[s] for s in {r["sha"] for r in rows} if s in known]
    return {"commits": len(got), "usd": sum(got)} if got else None


def _nice(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}"


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


def _s(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _shallow_note(s: dict) -> list[str]:
    if not s.get("shallow"):
        return []
    return [f"  - Shallow clone, so part of the year may be missing: {', '.join(s['shallow'][:5])}. For all of it: git fetch --unshallow"]


def render(s: dict, everyone: bool = False) -> str:
    whose = "EVERYONE'S" if everyone else "YOUR"
    out = [f"{whose} {s['year']} IN CODE" + (f"   (so far: 1 Jan to {_nice(s['to'])})" if s["so_far"] else ""), ""]
    code, ai, ln = s["code_commits"], s["labelled"], s["lines"]
    out += [f"  {_s(s['commits'], 'commit')} in {_s(len(s['repos']), 'repo')}, on {_s(s['active_days'], 'day')}"]
    if s["streak"] > 1:
        out += [f"  Longest streak   {_s(s['streak'], 'day')} in a row, from {_nice(s['streak_from'])}"]
    b = s["busiest"]
    out += [f"  Busiest day      {_nice(b['day'])}, with {_s(b['commits'], 'commit')}",
            f"  Weekends         {s['weekend'] / s['commits']:.0%} of commits      Midnight to 5 am   {s['night'] / s['commits']:.0%}", ""]
    if not code:
        return "\n".join(out + ["  None of these commits added code, so there is nothing more to show.", *_shallow_note(s), ""])
    out += [f"  WITH AI   {ai / code:.0%} of {'the' if everyone else 'your'} code commits carry an AI tool's label ({ai:,} of {code:,})"]
    if ai:
        out += ["            " + ", ".join(f"{TOOL_NAMES.get(t, t)} {n:,}" for t, n in s["tools"].items()), ""]
        top = max(m["code"] for m in s["months"])
        last = date.fromisoformat(s["to"]).month
        begin = next(i for i, m in enumerate(s["months"]) if m["code"])
        for m in s["months"][begin:last]:
            full = round(30 * m["code"] / top)
            lab = round(full * m["labelled"] / m["code"]) if m["code"] else 0
            tail = f"{m['code']:>5,}   {m['labelled'] / m['code']:.0%} AI" if m["code"] else "    –"
            out += [f"    {m['month']}  {'█' * lab + '░' * (full - lab):<30} {tail}"]
        out += ["         █ AI-labelled   ░ other code commits", ""]
        f = s["first_labelled"]
        out += [f"  First AI-labelled commit of the year   {_nice(f['day'])}, {f['repo']}", f"    {_short(f['subject'], 90)}", ""]
    else:
        out += ["            Many people use these tools without a label, so this can be too low.", ""]
    out += [f"  STILL STANDING   {ln['standing'] / ln['added']:.0%} of the code lines added this year are still there ({ln['standing']:,} of {ln['added']:,})"]
    w = s["lasting"]
    out += [f"    Biggest survivor: {_nice(w['day'])}, {w['repo']}, {w['standing']:,} of its {w['added']:,} lines", f"    {_short(w['subject'], 90)}", ""]
    r = s["rework"]
    shown = [(label, r[k]) for label, k in (("AI-labelled", "labelled"), ("Other", "other")) if r[k]["commits"] >= MIN_RATE]
    if shown:
        out += ["  REWORKED WITHIN 30 DAYS   (later commits deleted 30% or more of a commit's lines)"]
        out += [f"    {label:<12} {g['reworked'] / g['commits']:.1%} ({g['reworked']:,} of {g['commits']:,})" for label, g in shown] + [""]
    if len(s["repos"]) > 1:
        width = min(32, max(len(x["repo"]) for x in s["repos"][:8]) + 2)
        out += [f"    {'Repo':<{width}}{'Commits':>8}{'AI-labelled':>13}{'Still standing':>16}"]
        for x in s["repos"][:8]:
            out += [f"    {_short(x['repo'], width - 2):<{width}}{x['commits']:>8,}{(format(x['labelled'] / x['code'], '.0%') if x['code'] else '–'):>13}"
                    f"{(format(x['standing'] / x['added'], '.0%') if x['added'] else '–'):>16}"]
        if len(s["repos"]) > 8:
            out += [f"    and {_s(len(s['repos']) - 8, 'more repo')}"]
        out += [""]
    if s.get("spend"):
        out += [f"  aimpg has a recorded AI cost for {s['spend']['commits']:,} of these commits: about ${s['spend']['usd']:,.0f} at list prices.",
                "  This line is never put on the card.", ""]
    out += ["How to read this",
            "  - Labels undercount AI use: work done with AI but without a label counts as \"other\".",
            "  - Lines from late in the year have had less time to be deleted, so \"still standing\" flatters recent work.",
            "  - Lines are distinct, non-trivial lines in code files. Docs, config, lock files and copied-in libraries are left out.",
            "  - Only each repo's main branch is read. Deleted is not the same as wrong.",
            "  - Days and hours are on the clock of whoever made the commit.",
            "  - `aimpg repo` also counts docs and config lines of the same commits, so its rework rate can differ a little."]
    out += _shallow_note(s)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- the share card

def card_svg(s: dict, everyone: bool = False) -> str:
    """The card: counts and rates only. No repo names, commit messages, people or costs."""
    from html import escape as e

    from aimpg.card import H, W

    code, ai, ln = s["code_commits"], s["labelled"], s["lines"]
    standing = f"{ln['standing'] / ln['added']:.0%}"
    big, label = (f"{ai / code:.0%}", f"of {'all' if everyone else 'my'} code commits carried an AI label") if ai else (standing, "of the code lines added are still there")
    facts = [(f"{s['commits']:,}", "commits"), (f"{len(s['repos']):,}", "repo" if len(s["repos"]) == 1 else "repos")]
    facts += [(standing, "of the code still standing")] if ai else [(f"{s['active_days']:,}", "days with a commit")]
    facts += [(f"{s['streak']:,}", "day streak")]
    xs = (72, 330, 520, 930)
    cells = "".join(f'<text x="{x}" y="528" class="v">{e(v)}</text><text x="{x}" y="560" class="k">{e(k)}</text>' for x, (v, k) in zip(xs, facts))
    top = max(m["code"] for m in s["months"])
    bars = ""
    for i, m in enumerate(s["months"]):
        x, full = 72 + i * 88.9, 120 * m["code"] / top
        lab = full * m["labelled"] / m["code"] if m["code"] else 0
        bars += (f'<rect x="{x:.1f}" y="{428 - full:.1f}" width="66" height="{full:.1f}" fill="#3b6b65"/>'
                 f'<rect x="{x:.1f}" y="{428 - lab:.1f}" width="66" height="{lab:.1f}" fill="#f0ad3a"/>'
                 f'<text x="{x + 33:.1f}" y="454" class="m" text-anchor="middle">{m["month"]}</text>')
    legend = ('<rect x="838" y="250" width="16" height="16" fill="#f0ad3a"/><text x="862" y="265" class="m">AI-labelled</text>'
              '<rect x="990" y="250" width="16" height="16" fill="#3b6b65"/><text x="1014" y="265" class="m">other</text>') if ai else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<style>
.bg{{fill:#10292a}} .k{{font:500 22px "IBM Plex Sans",Helvetica,Arial,sans-serif;fill:#9fb9b2}}
.v{{font:700 40px "IBM Plex Mono",Menlo,monospace;fill:#ffffff}} .m{{font:500 18px "IBM Plex Mono",Menlo,monospace;fill:#9fb9b2}}
.eyebrow{{font:600 22px "IBM Plex Mono",Menlo,monospace;fill:#f0ad3a;letter-spacing:3px}}
.big{{font:800 132px "Archivo","Helvetica Neue",Arial,sans-serif;fill:#ffffff}}
.biglabel{{font:500 30px "IBM Plex Sans",Helvetica,Arial,sans-serif;fill:#e2ece8}}
.foot{{font:500 20px "IBM Plex Mono",Menlo,monospace;fill:#9fb9b2}}
</style>
<rect class="bg" width="{W}" height="{H}"/>
<rect x="0" y="0" width="{W}" height="8" fill="#f0ad3a"/>
<text x="72" y="80" class="eyebrow">{"OUR" if everyone else "MY"} {s["year"]} IN CODE</text>
<text x="66" y="212" class="big">{e(big)}</text>
<text x="72" y="264" class="biglabel">{e(label)}</text>
{legend}
{bars}
{cells}
<text x="72" y="606" class="foot">from git history, code commits per month</text>
<text x="1128" y="606" class="foot" text-anchor="end">see yours: uvx aimpg year</text>
</svg>
'''


def post_text(s: dict, everyone: bool = False) -> str:
    code, ai, ln = s["code_commits"], s["labelled"], s["lines"]
    my, i = ("our", "we") if everyone else ("my", "I")
    first = f"{ai / code:.0%} of {my} code commits carried an AI label. " if ai else ""
    return (f"{my.capitalize()} {s['year']} in code: {_s(s['commits'], 'commit')} in {_s(len(s['repos']), 'repo')}. {first}"
            f"{ln['standing'] / ln['added']:.0%} of the code lines {i} added are still standing. From git history alone, nothing uploaded. See yours: uvx aimpg year")


def add_parser(sub) -> None:
    p = sub.add_parser("year", help="your year of coding with AI: one repo or a folder of repos, with a card to share (no logs needed)")
    p.add_argument("paths", nargs="*", type=Path, default=[Path(".")], help="a repo, or a folder with repos in it, e.g. ~/code (default: current folder)")
    p.add_argument("--year", type=int, default=None, help="the year (default: this year; in January, last year)")
    p.add_argument("--author", action="append", default=[], metavar="NAME_OR_EMAIL", help="also count commits under this name or email (repeatable)")
    p.add_argument("--everyone", action="store_true", help="count everyone's commits, not only yours")
    p.add_argument("--share", type=Path, nargs="?", const=Path("aimpg-year.svg"), default=None, metavar="FILE",
                   help="also write a share card (SVG, plus PNG where possible): counts only, no repo names")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON")


def _whose_hint(repos: list[str]) -> str:
    if not any(_config(r, "user.email") or _config(r, "user.name") for r in repos):
        return " Git has no name or email set here, so aimpg can't tell which are yours: add --author YOUR_EMAIL, or --everyone."
    return " If you commit under another name or email, add --author. For the whole team: --everyone."


def main(args, now: float | None = None) -> int:
    now = time.time() if now is None else now
    today = datetime.fromtimestamp(now)
    year = args.year or (today.year - 1 if today.month == 1 else today.year)
    if not 1990 <= year <= today.year:
        print(f"--year must be between 1990 and {today.year}.")
        return 1
    repos = find_repos(args.paths)
    if not repos:
        print(f"No git repos found in {', '.join(map(str, args.paths))} (looked {DEPTH} folders deep). Try the folder your projects are in: aimpg year ~/code")
        return 1
    rows, unread, tty = [], [], sys.stderr.isatty()
    for i, repo in enumerate(repos, 1):
        if tty and len(repos) > 1:
            print(f"\r\033[Kreading {i} of {len(repos)}: {Path(repo).name}", end="", file=sys.stderr, flush=True)
        try:
            rows += read_repo(repo, _start(year), _start(year + 1), args.author, args.everyone)
        except (gitkept.GitError, OSError) as exc:
            unread.append((Path(repo).name, str(exc).strip().splitlines()[-1] if str(exc).strip() else "git failed"))
    if tty and len(repos) > 1:
        print("\r\033[K", end="", file=sys.stderr, flush=True)
    for name, why in unread:
        print(f"(Couldn't read {name}: {why})")
    shallow = [Path(r).name for r in repos if _cut_off(r)]
    if not rows:
        print("\n".join(_shallow_note({"shallow": shallow})) + "\n" if shallow else "", end="")
        who = "commits" if args.everyone else "commits of yours"
        print(f"No {who} from {year} in {_s(len(repos), 'repo')}." + ("" if args.everyone else _whose_hint(repos)))
        return 1
    s = summarize(rows, year, now)
    s["spend"] = spend(rows)
    s["shallow"] = shallow
    print(render(s, args.everyone), end="")
    if args.json:
        args.json.write_text(json.dumps(s, indent=1))
    if args.share:
        if not s["code_commits"]:
            print("\nNo share card: none of these commits added code.")
            return 0
        from aimpg import card

        svg = args.share.with_suffix(".svg")
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(card_svg(s, args.everyone))
        try:
            png = card.to_png(svg)
        except Exception as exc:  # the card itself is written; a renderer problem must not hide it
            print(f"\n(Couldn't render the PNG: {exc}; the SVG is still written.)")
            png = None
        print(f"\nShare card: {png or svg} (counts and rates only: no repo names, commit messages, people or costs)")
        print(f"Post text:  {post_text(s, args.everyone)}")
    elif s["code_commits"]:
        print("\nWant a card to share? Add --share (counts only, no repo names).")
    return 0
