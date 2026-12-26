"""`aimpg price`: what did this code cost to write, and what did the code you threw away cost?

aimpg knows what each AI-assisted commit cost (from the agent's logs, kept in its own history). This spreads a commit's
cost evenly over the lines it added and then looks for those lines in the repo today. Lines that are still there give a
file, a folder or a function its price. Lines that are gone are what was paid for and thrown away.

Lines are matched by their text in the same file, so work that was squashed or rebased is still found. A file that was
renamed, or a block that moved, is recognised when at least MOVE_LINES longer lines of it turn up in another file. A line
written twice was paid for twice: its price includes the earlier attempts.

Even spreading is a convention, not a measurement: nobody can say which of a commit's lines took the most thinking. Read a
price as "this file's share of what the commits that wrote it cost". Everything stays on this machine.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from aimpg import gitkept, ledger
from aimpg.gone import MOVE_CHARS, MOVE_LINES
from aimpg.repo import NotARepo, _day, _git

# Files nobody writes line by line: they would soak up a commit's cost
GENERATED = re.compile(r"(^|/)(package-lock\.json|uv\.lock|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum)$|\.lock$|\.min\.(js|css)$|\.(svg|csv|jsonl|snap|ipynb|map)$"
                       r"|(^|/)(vendor|third_party|node_modules|dist|build|generated)/", re.I)
TOP = 10
MAX_BYTES = 2_000_000
# The start of something with a name, in most languages: def, class, function, func, fn, or a const holding a function
_NAMED = re.compile(r"^(?P<indent>\s*)(?:@?\w+\s+)*?(?:async\s+)?(?:def|class|function\*?|func|fn|interface|struct|trait|impl)\s+(?:\([^)]*\)\s*)?(?P<name>[A-Za-z_$][\w$]*)"
                    r"|^(?P<indent2>\s*)(?:export\s+)?(?:const|let|var)\s+(?P<name2>[A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function|\([^)]*\)\s*(?::[^=]+)?=>|\w+\s*=>)")


def head_lines(repo: str) -> dict[str, list[str]]:
    """file -> its lines at HEAD, for text files a person or an agent writes."""
    out = {}
    for path in _git(repo, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "HEAD").splitlines():
        if GENERATED.search(path):
            continue
        full = Path(repo) / path
        try:
            if full.is_symlink() or full.stat().st_size > MAX_BYTES:
                continue
            text = full.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        out[path] = text.splitlines()
    return out


def _key(line: str) -> str | None:
    line = line.strip()
    return line if len(line) >= gitkept._MIN_LINE else None


def work(repo: str, costs: dict[str, dict]) -> list[dict]:
    """One entry per commit with a recorded cost: its price per line and the lines it added, per file."""
    if not costs:
        return []
    since = min(c["ts"] for c in costs.values()) - 86400
    out = []
    for c in gitkept.load_commits(repo, since):
        if c.sha not in costs:
            continue
        added = {p: lines for p, lines in c.added.items() if lines and not GENERATED.search(p)}
        n = sum(map(len, added.values()))
        out.append({"sha": c.sha, "ts": c.ts, "subject": c.subject, "usd": costs[c.sha]["usd"], "lines": n, "per_line": costs[c.sha]["usd"] / n if n else 0.0, "added": added})
    return sorted({w["sha"]: w for w in out}.values(), key=lambda w: w["ts"])


def summarize(repo: str, costs: dict[str, dict] | None = None) -> dict:
    top = _git(repo, "rev-parse", "--show-toplevel")
    if not _git(top, "rev-list", "-n", "1", "--all"):
        raise NotARepo("this repo has no commits yet")
    known = {r["sha"]: r for r in (ledger.load() if costs is None else costs).values() if r.get("usd")}
    done = work(top, known)
    here = head_lines(top)
    today = {p: {k for line in lines if (k := _key(line))} for p, lines in here.items()}
    where: dict[str, set[str]] = defaultdict(set)
    for p, lines in today.items():
        for line in lines:
            if len(line) >= MOVE_CHARS:
                where[line].add(p)
    paid: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))  # file today -> line -> dollars
    gone_file: Counter = Counter()
    gone_lines: Counter = Counter()
    gone_commit: list[dict] = []
    standing = gone = no_lines = 0.0
    for w in done:
        if not w["lines"]:
            no_lines += w["usd"]
            continue
        lost = 0
        for path, lines in w["added"].items():
            stay = lines & today.get(path, set())
            for line in stay:
                paid[path][line] += w["per_line"]
            left = lines - stay
            moved = Counter(p for line in left if len(line) >= MOVE_CHARS for p in where.get(line, ()) if p != path)
            for to in [p for p, n in moved.most_common() if n >= MOVE_LINES]:
                there = left & today[to]
                for line in there:
                    paid[to][line] += w["per_line"]
                left -= there
            lost += len(left)
            gone_file[path] += len(left) * w["per_line"]
            gone_lines[path] += len(left)
        standing += (w["lines"] - lost) * w["per_line"]
        gone += lost * w["per_line"]
        gone_commit.append({"sha": w["sha"], "day": _day(w["ts"]), "subject": w["subject"], "usd": w["usd"], "gone_usd": lost * w["per_line"], "gone_share": lost / w["lines"]})
    files = []
    for path, lines in here.items():
        keys = [k for line in lines if (k := _key(line))]
        price = paid.get(path, {})
        if price:
            files.append({"file": path, "usd": sum(price.values()), "lines": len(lines), "priced": sum(k in price for k in keys) / len(keys)})
    return {"repo": Path(top).name, "commits": len(done), "usd": sum(w["usd"] for w in done), "from": min((w["ts"] for w in done), default=None),
            "standing": standing, "gone": gone, "no_lines": no_lines, "files": sorted(files, key=lambda f: -f["usd"]),
            "gone_files": [{"file": p, "usd": v, "lines": gone_lines[p], "deleted": p not in here} for p, v in gone_file.most_common() if v > 0],
            "gone_commits": sorted(gone_commit, key=lambda c: -c["gone_usd"]), "_paid": paid, "_here": here}


def parts(lines: list[str], price: dict[str, float]) -> list[dict]:
    """The named pieces of one file (functions, classes) with their price. A line belongs to the innermost piece it is in."""
    marks = []
    for i, line in enumerate(lines):
        m = _NAMED.match(line)
        if m:
            marks.append((i, len((m["indent"] or m["indent2"] or "").expandtabs(4)), m["name"] or m["name2"]))
    owner: list[int | None] = [None] * len(lines)
    for n, (start, indent, _) in enumerate(marks):
        end = start + 1
        while end < len(lines):
            line = lines[end]
            if line.strip() and len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip()) <= indent and not re.match(r"^\s*[)\]}]", line):
                break
            end += 1
        for i in range(start, end):
            owner[i] = n
    out = [{"name": name, "line": start + 1, "lines": 0, "usd": 0.0} for start, _, name in marks]
    rest = {"name": "(everything else)", "line": 1, "lines": 0, "usd": 0.0}
    seen: set[str] = set()
    for i, line in enumerate(lines):
        piece = rest if owner[i] is None else out[owner[i]]
        piece["lines"] += 1
        k = _key(line)
        if k and k in price and k not in seen:  # the same text twice in a file was paid for once per commit
            seen.add(k)
            piece["usd"] += price[k]
    return sorted([p for p in [*out, rest] if p["usd"] > 0], key=lambda p: -p["usd"])


def _usd(x: float) -> str:
    return f"${x:,.0f}" if x >= 1000 else f"${x:,.2f}"


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else "…" + text[-(n - 1):]


HOW = ["How to read this",
       "  - A commit's cost is spread evenly over the lines it added. That is a convention: no one knows which line took the most work.",
       "  - Cost is at API list prices, so on a subscription read it as the size of the work, not your bill.",
       "  - Only commits whose logs aimpg has seen are priced. Run `aimpg report` now and then: Claude Code deletes logs after 30 days.",
       "  - Thrown away is not the same as wasted. A first version that taught you something was worth paying for."]


def render(s: dict, limit: int = TOP) -> str:
    out = [f"WHAT THE CODE IN {s['repo']} COST", ""]
    if not s["commits"]:
        return "\n".join([*out, "No commit here has a recorded AI cost yet. Run `aimpg report` first: it reads your Claude Code and Codex logs", "and keeps what each commit cost.", ""])
    spent = s["standing"] + s["gone"]
    out += [f"  {s['commits']:,} commits with a recorded cost since {_day(s['from'])}: {_usd(s['usd'])}"]
    if spent:
        out += [f"    still in the code   {_usd(s['standing']):>10}   {s['standing'] / spent:4.0%}", f"    thrown away         {_usd(s['gone']):>10}   {s['gone'] / spent:4.0%}"]
    if s["no_lines"]:
        out += [f"    added no lines      {_usd(s['no_lines']):>10}"]
    out += ["", "  MOST EXPENSIVE FILES", f"    {'Cost':>10}  {'Per line':>9}  {'Lines':>6}  File"]
    for f in s["files"][:limit]:
        n = f["lines"] * f["priced"]
        note = f"   ({f['priced']:.0%} of its lines priced)" if f["priced"] < 0.8 else ""
        out += [f"    {_usd(f['usd']):>10}  {'$' + format(f['usd'] / n, '.3f') if n else '–':>9}  {f['lines']:>6,}  {_short(f['file'], 60)}{note}"]
    if s["gone_files"]:
        out += ["", "  MOST EXPENSIVE CODE YOU THREW AWAY", f"    {'Cost':>10}  {'Lines':>6}  File"]
        for f in s["gone_files"][:max(3, limit // 2)]:
            out += [f"    {_usd(f['usd']):>10}  {f['lines']:>6,}  {_short(f['file'], 60)}{'   (deleted)' if f['deleted'] else ''}"]
    out += ["", "  One file, function by function:  aimpg price PATH", ""]
    return "\n".join([*out, *HOW]) + "\n"


def render_file(s: dict, path: str, limit: int = 20) -> str:
    lines, price = s["_here"][path], s["_paid"].get(path, {})
    total = sum(price.values())
    out = [f"WHAT {path} COST", ""]
    if not total:
        return "\n".join([*out, "None of its lines come from a commit with a recorded AI cost.", ""])
    got = parts(lines, price)
    out += [f"  {_usd(total)} for {len(lines):,} lines", ""]
    width = max(len(p["name"]) for p in got[:limit])
    top = got[0]["usd"]
    for p in got[:limit]:
        out += [f"    {_usd(p['usd']):>9}  {'█' * max(1, round(20 * p['usd'] / top)):<20}  {p['name']:<{width}}  line {p['line']:,}, {p['lines']:,} lines"]
    if len(got) > limit:
        out += [f"    {_usd(sum(p['usd'] for p in got[limit:])):>9}  in {len(got) - limit:,} smaller pieces"]
    return "\n".join([*out, "", *HOW]) + "\n"


def add_parser(sub) -> None:
    p = sub.add_parser("price", help="what each file and function cost to write with AI, and what the code you threw away cost")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="a repo, or one file in it (default: current folder)")
    p.add_argument("--top", type=int, default=TOP, help=f"rows to show (default {TOP})")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON")


def main(args) -> int:
    path = args.path.expanduser()
    if args.top < 1:
        print("--top must be at least 1.")
        return 1
    if not path.exists():
        print(f"No such file or folder: {path}")
        return 1
    folder = path if path.is_dir() else path.parent
    try:
        s = summarize(str(folder))
        if path.is_file():
            name = path.resolve().relative_to(Path(_git(str(folder), "rev-parse", "--show-toplevel")).resolve()).as_posix()
            if name not in s["_here"]:
                print(f"{name} is not a text file in the latest commit (or it is generated), so it has no price.")
                return 1
            print(render_file(s, name, max(args.top, 20)), end="")
        else:
            print(render(s, args.top), end="")
    except NotARepo as exc:
        print(f"Can't read git history in {folder}: {exc}")
        return 1
    if args.json:
        args.json.write_text(json.dumps({k: v for k, v in s.items() if not k.startswith("_")}, indent=1))
    return 0
