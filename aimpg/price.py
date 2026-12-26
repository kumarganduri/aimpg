"""`aimpg price`: what did this code cost to write, and what did the code you threw away cost?

aimpg knows what each AI-assisted commit cost (from the agent's logs, kept in its own history). This spreads a commit's
cost evenly over the lines it added and then looks for those lines in the repo today. Lines that are still there give a
file, a folder or a function its price. Lines that are gone are what was paid for and thrown away.

Lines are matched by their text in the same file, so work that was squashed or rebased is still found. Spaces, quotes,
semicolons and trailing commas are ignored, so a code formatter does not make everything look rewritten (one that breaks
lines differently still does, in part). Renames that git recognises are followed, and a moved block is recognised when at
least MOVE_LINES longer lines of it, not found all over the repo, turn up in another file. A line written twice was paid
for twice: its price includes the earlier attempts. A line that lives only on another branch is "not merged".

Even spreading is a convention, not a measurement: nobody can say which of a commit's lines took the most thinking. Read a
price as "this file's share of what the commits that wrote it cost". Everything stays on this machine.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from aimpg import gitkept, labels, ledger
from aimpg.gone import MOVE_CHARS, MOVE_LINES
from aimpg.repo import NotARepo, _day, _git

# Files nobody writes line by line: they would soak up a commit's cost
GENERATED = re.compile(r"(^|/)(package-lock\.json|uv\.lock|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum)$|\.lock$|\.min\.(js|css)$|\.(svg|csv|jsonl|snap|ipynb|map)$"
                       r"|(^|/)(vendor|third_party|node_modules|dist|build|generated)/", re.I)
TOP = 10
MAX_BYTES = 2_000_000
# The start of something with a name, in most languages: def, class, function, func, fn, or a const holding a function
_WORDS = r"(?:(?:export|default|public|private|protected|internal|static|final|abstract|override|virtual|inline|async|unsafe|extern|const|suspend|open|pub(?:\([^)]*\))?)\s+)*"
_NAMED = re.compile(rf"^(?P<indent>\s*){_WORDS}(?P<kind>def|class|function\s*\*?|func|fn|fun|interface|struct|trait|impl|type)\s*(?:<[^>]*>)?\s*(?:\([^)]*\)\s*)?(?P<name>[A-Za-z_$][\w$]*)"
                    r"(?=\s*[(<:{=]|\s+(?:extends|implements|for|struct|interface|where)\b|\s*$)"
                    r"|^(?P<indent2>\s*)(?:export\s+)?(?:const|let|var)\s+(?P<name2>[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function|(?:<[^>]*>\s*)?\([^)]*\)\s*(?::[^=]+)?=>|\w+\s*=>)")
_FUNCTION = re.compile(r"def|function|func|fn|fun")  # the rest are containers: a class is not "one function"
COMMON = 3  # a line found in this many files (a licence header, an import) says nothing about where a block moved
MAX_TIPS = 100


def head_lines(repo: str) -> tuple[dict[str, list[str]], set[str]]:
    """(file -> its lines in the latest commit, for text files a person or an agent writes; the paths left out because they are
    links, submodules, binaries or very large). Work that is not committed yet has no price."""
    blobs, left_out = [], set()
    for row in _git(repo, "-c", "core.quotePath=false", "ls-tree", "-r", "-l", "-z", "HEAD").split("\0"):
        meta, _, path = row.partition("\t")
        got = meta.split()
        if len(got) != 4 or GENERATED.search(path):
            continue
        if got[1] == "blob" and got[0] != "120000" and int(got[3]) <= MAX_BYTES:
            blobs.append((got[2], path))
        else:
            left_out.add(path)
    out: dict[str, list[str]] = {}
    if not blobs:
        return out, left_out
    raw = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input="\n".join(b for b, _ in blobs).encode() + b"\n", capture_output=True, check=True).stdout
    at = 0
    for _, path in blobs:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[-1])
        body, at = raw[end + 1:end + 1 + size], end + size + 2
        if b"\0" in body[:8000]:
            left_out.add(path)
        else:
            out[path] = body.decode(errors="replace").removesuffix("\n").split("\n")
    return out, left_out


_NOISE = re.compile(r"[\s;]+|,$")


def _norm(line: str) -> str:
    """What a formatter does not change."""
    return _NOISE.sub("", line.strip()).replace('"', "'").replace("`", "'").removesuffix(",") or line


def _key(line: str) -> str | None:
    line = line.strip()
    return _norm(line) if len(line) >= gitkept._MIN_LINE else None


def _renames(repo: str, since: float) -> list[tuple[float, str, str]]:
    """(when, old path, new path) for each rename git recognises on the way to the latest commit, oldest first."""
    out, when = [], 0.0
    got = _git(repo, "-c", "core.quotePath=false", "log", "HEAD", "-M", "--diff-filter=R", "--name-status", f"--since={int(since)}", "--format=@%ct")
    for line in got.splitlines():
        if line.startswith("@"):
            when = float(line[1:])
        elif line.startswith("R") and line.count("\t") == 2:
            _, old, new = line.split("\t")
            out.append((when, old, new))
    return out[::-1]


def _tips(repo: str) -> list[str]:
    """The latest commit of every branch and worktree that is not part of HEAD's history, newest first."""
    refs = _git(repo, "for-each-ref", "--sort=-committerdate", "--format=%(objectname)", "--no-merged=HEAD", "refs/heads", "refs/remotes").split()
    trees = re.findall(r"(?m)^HEAD ([0-9a-f]+)$", _git(repo, "worktree", "list", "--porcelain"))
    return list(dict.fromkeys([*refs, *trees]))[:MAX_TIPS]


def _unmerged(repo: str) -> dict[str, set[str]]:
    """file -> the lines that some other branch has and HEAD's history has never had: work that is still waiting."""
    out: dict[str, set[str]] = defaultdict(set)
    for tip in _tips(repo):
        try:
            text = _git(repo, "-c", "core.quotePath=false", "diff", "--no-color", "--no-renames", "--unified=0", "--no-ext-diff", "--no-textconv",
                        "--src-prefix=a/", "--dst-prefix=b/", f"HEAD...{tip}")
        except NotARepo:  # no common history
            continue
        for c in gitkept._parse_patch_log(f"{gitkept._REC}{'0' * 40}{gitkept._FLD}0{gitkept._FLD}{gitkept._FLD}\n{text}"):
            for path, lines in c.added.items():
                out[path] |= {_norm(line) for line in lines}
    return out


def work(repo: str, costs: dict[str, dict], left_out: set[str] = frozenset()) -> tuple[list[dict], dict[str, set[str]]]:
    """(one entry per commit with a recorded cost: its price per line and the lines it added, per file; and for each file,
    every line that was ever added to it on the way to the latest commit)."""
    landed: dict[str, set[str]] = defaultdict(set)
    if not costs:
        return [], landed
    since = min(c["ts"] for c in costs.values()) - 86400
    on_head = set(_git(repo, "rev-list", f"--since={int(since)}", "HEAD").split())
    out = {}
    for c in gitkept.load_commits(repo, since):
        if c.sha in on_head:
            for p, lines in c.added.items():
                landed[p] |= {_norm(line) for line in lines}
        if c.sha not in costs or c.sha in out:
            continue
        added = {p: got for p, lines in c.added.items() if p not in left_out and not GENERATED.search(p)
                 and (got := {_norm(line) for line in lines if not line.startswith("Subproject commit ")})}
        n = sum(map(len, added.values()))
        out[c.sha] = {"sha": c.sha, "ts": c.ts, "subject": c.subject, "usd": costs[c.sha]["usd"], "lines": n,
                      "per_line": costs[c.sha]["usd"] / n if n else 0.0, "added": added}
    return sorted(out.values(), key=lambda w: (w["ts"], w["sha"])), landed


def _known(costs: dict[str, dict]) -> dict[str, dict]:
    """sha -> its record. The same commit seen in two copies of a repo has two; the fuller one counts."""
    out: dict[str, dict] = {}
    for r in costs.values():
        if r.get("usd") and r["usd"] > out.get(r["sha"], {"usd": 0})["usd"]:
            out[r["sha"]] = r
    return out


def summarize(repo: str, costs: dict[str, dict] | None = None, under: str = "") -> dict:
    """The numbers `aimpg price` prints. `under` ("src/api/") limits them to one folder."""
    top = _git(repo, "rev-parse", "--absolute-git-dir") if _git(repo, "rev-parse", "--is-bare-repository") == "true" else _git(repo, "rev-parse", "--show-toplevel")
    if not _git(top, "rev-list", "-n", "1", "--all"):
        raise NotARepo("this repo has no commits yet")
    if subprocess.run(["git", "-C", top, "rev-parse", "-q", "--verify", "HEAD"], capture_output=True).returncode:
        raise NotARepo("the branch you are on has no commits yet")
    known = _known(ledger.load() if costs is None else costs)
    here, left_out = head_lines(top)
    done, landed = work(top, known, left_out)
    found = {w["sha"] for w in done}
    lost_track = [] if under else [r for sha, r in known.items() if r.get("repo") and Path(r["repo"]) == Path(top) and sha not in found]
    if under:
        here = {p: v for p, v in here.items() if p.startswith(under)}
        for w in done:
            w["added"] = {p: v for p, v in w["added"].items() if p.startswith(under)}
            w["lines"] = sum(map(len, w["added"].values()))
            w["usd"] = w["lines"] * w["per_line"]
        done = [w for w in done if w["lines"]]
    renames = _renames(top, done[0]["ts"] - 86400) if done else []
    waiting = _unmerged(top) if done else {}
    today = {p: {k for line in lines if (k := _key(line))} for p, lines in here.items()}
    where: dict[str, set[str]] = defaultdict(set)
    for p, lines in today.items():
        for line in lines:
            if len(line) >= MOVE_CHARS:
                where[line].add(p)
    paid: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))  # file today -> line -> dollars
    gone_file: Counter = Counter()
    gone_lines: Counter = Counter()
    standing = gone = not_merged = no_lines = 0.0
    for w in done:
        if not w["lines"]:
            no_lines += w["usd"]
            continue
        for path, lines in w["added"].items():
            now = path
            for when, old, new in renames:
                if when >= w["ts"] and old == now:
                    now = new
            left = set(lines)

            def take(file: str, got: set[str]) -> None:
                nonlocal standing
                for line in got:
                    paid[file][line] += w["per_line"]
                standing += len(got) * w["per_line"]
                left.difference_update(got)

            take(now, left & today.get(now, set()))
            moved = Counter(p for line in left if len(line) >= MOVE_CHARS and len(where.get(line, ())) < COMMON for p in where.get(line, ()) if p != now)
            for to in sorted((p for p, n in moved.items() if n >= MOVE_LINES), key=lambda p: (-moved[p], p)):
                take(to, left & today[to])
            never = {line for line in left if line not in landed.get(path, ()) and line in waiting.get(path, ())}
            not_merged += len(never) * w["per_line"]
            left -= never
            gone += len(left) * w["per_line"]
            gone_file[path] += len(left) * w["per_line"]
            gone_lines[path] += len(left)
    files, dearest = [], None
    for path, lines in here.items():
        price = paid.get(path)
        if not price:
            continue
        keys = [k for line in lines if (k := _key(line))]
        files.append({"file": path, "usd": sum(price.values()), "lines": len(lines), "priced": sum(k in price for k in keys) / len(keys)})
        if not labels.NOT_CODE.search(path):
            for q in parts(lines, price):
                if q["function"] and (dearest is None or q["usd"] > dearest["usd"]):
                    dearest = {"lines": q["lines"], "usd": q["usd"]}
    return {"repo": Path(top).name.removesuffix(".git") + (f"/{under.rstrip('/')}" if under else ""), "commits": len(done), "usd": sum(w["usd"] for w in done),
            "from": min((w["ts"] for w in done), default=None), "standing": standing, "gone": gone, "not_merged": not_merged, "no_lines": no_lines,
            "lost_track": {"commits": len(lost_track), "usd": sum(r["usd"] for r in lost_track)}, "dearest": dearest,
            "shallow": _git(top, "rev-parse", "--is-shallow-repository") == "true", "files": sorted(files, key=lambda f: (-f["usd"], f["file"])),
            "gone_files": [{"file": p, "usd": v, "lines": gone_lines[p], "deleted": p not in here} for p, v in sorted(gone_file.items(), key=lambda x: (-x[1], x[0])) if v > 1e-9],
            "_paid": paid, "_here": here}


def parts(lines: list[str], price: dict[str, float]) -> list[dict]:
    """The named pieces of one file (functions, classes) with their price. A line belongs to the innermost piece it is in."""
    marks = []
    for i, line in enumerate(lines):
        m = _NAMED.match(line)
        if m:
            marks.append((i, len((m["indent"] or m["indent2"] or "").expandtabs(4)), m["name"] or m["name2"], not m["kind"] or bool(_FUNCTION.match(m["kind"]))))
    owner: list[int | None] = [None] * len(lines)
    for n, (start, indent, _, _) in enumerate(marks):
        end = start + 1
        while end < len(lines):
            line = lines[end]
            if line.strip() and len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip()) <= indent and not re.match(r"^\s*([)\]}{]|where\b)", line):
                break
            end += 1
        for i in range(start, end):
            owner[i] = n
    out = [{"name": name, "line": start + 1, "lines": 0, "usd": 0.0, "function": function} for start, _, name, function in marks]
    rest = {"name": "(outside functions)", "line": 1, "lines": 0, "usd": 0.0, "function": False}
    times = Counter(k for line in lines if (k := _key(line)))
    for i, line in enumerate(lines):
        piece = rest if owner[i] is None else out[owner[i]]
        piece["lines"] += 1
        k = _key(line)
        if k and k in price:  # the same text several times in a file shares one price
            piece["usd"] += price[k] / times[k]
    return sorted([p for p in [*out, rest] if p["usd"] > 0], key=lambda p: -p["usd"])


def _usd(x: float) -> str:
    return f"${x:,.0f}" if x >= 1000 else f"${x:,.2f}"


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else "…" + text[-(n - 1):]


HOW = ["How to read this",
       "  - A commit's cost is spread evenly over the lines it added. That is a convention: no one knows which line took the most work.",
       "  - Cost is at API list prices, so on a subscription read it as the size of the work, not your bill.",
       "  - Only commits whose logs aimpg has seen are priced. Run this or `aimpg report` now and then: Claude Code deletes logs after 30 days.",
       "  - Thrown away means the text of the line is gone. Changing a line, or a formatter that re-breaks lines, counts too.",
       "  - It is not the same as wasted. A first version that taught you something was worth paying for."]


def render(s: dict, limit: int = TOP) -> str:
    out = [f"WHAT THE CODE IN {s['repo']} COST", ""]
    if not s["commits"]:
        return "\n".join([*out, "No commit here has a recorded AI cost. aimpg looked in the Claude Code and Codex logs on this machine; Claude Code", "deletes its logs after 30 days. To see what else aimpg can do here:  aimpg repo", ""])
    spent = s["standing"] + s["gone"]
    out += [f"  {s['commits']:,} commits with a recorded cost since {_day(s['from'])}: {_usd(s['usd'])}"]
    if spent:
        out += [f"    still in the code   {_usd(s['standing']):>10}   {s['standing'] / spent:4.0%}", f"    thrown away         {_usd(s['gone']):>10}   {s['gone'] / spent:4.0%}"]
    if s["not_merged"] >= 0.005:
        out += [f"    on other branches   {_usd(s['not_merged']):>10}          (not merged here)"]
    if s["lost_track"]["usd"] >= 0.005:
        n = s["lost_track"]["commits"]
        out += [f"    not counted         {_usd(s['lost_track']['usd']):>10}          ({n:,} commit{'' if n == 1 else 's'} git no longer has)"]
    if s["no_lines"]:
        out += [f"    added no lines      {_usd(s['no_lines']):>10}"]
    if s["dearest"]:
        out += [f"    dearest function    {_usd(s['dearest']['usd']):>10}   for {s['dearest']['lines']:,} lines"]
    out += ["", "  MOST EXPENSIVE FILES", f"    {'Cost':>10}  {'Per line':>9}  {'Lines':>6}  File"]
    for f in s["files"][:limit]:
        n = f["lines"] * f["priced"]
        note = f"   ({f['priced']:.0%} of its lines priced)" if f["priced"] < 0.8 else ""
        out += [f"    {_usd(f['usd']):>10}  {'$' + format(f['usd'] / n, '.3f') if n else '–':>9}  {f['lines']:>6,}  {_short(f['file'], 60)}{note}"]
    if s["gone_files"]:
        out += ["", "  MOST EXPENSIVE CODE YOU THREW AWAY", f"    {'Cost':>10}  {'Lines':>6}  File"]
        for f in s["gone_files"][:max(3, limit // 2)]:
            out += [f"    {_usd(f['usd']):>10}  {f['lines']:>6,}  {_short(f['file'], 60)}{'   (deleted)' if f['deleted'] else ''}"]
    if s["shallow"]:
        out += ["", "  This is a shallow clone, so some prices are wrong. Get the rest with: git fetch --unshallow"]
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


def card_svg(s: dict) -> str:
    """The card: totals only. No repo, file or function names, commit messages or people."""
    from aimpg.card import H, W

    spent = s["standing"] + s["gone"]
    share = s["gone"] / spent
    d = s["dearest"]
    row = lambda y, v, k: f'<text x="72" y="{y}" class="v">{v}</text><text x="330" y="{y}" class="k">{k}</text>'  # noqa: E731
    rows = row(430, _usd(s["standing"]), "of it is in code that is still there")
    if d:
        rows += row(492, _usd(d["usd"]), f"went into one function of {d['lines']:,} line{'' if d['lines'] == 1 else 's'}")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<style>
.bg{{fill:#10292a}} .k{{font:500 28px "IBM Plex Sans",Helvetica,Arial,sans-serif;fill:#c3d3ce}}
.v{{font:700 40px "IBM Plex Mono",Menlo,monospace;fill:#ffffff}}
.eyebrow{{font:600 22px "IBM Plex Mono",Menlo,monospace;fill:#f0ad3a;letter-spacing:3px}}
.big{{font:800 132px "Archivo","Helvetica Neue",Arial,sans-serif;fill:#ffffff}}
.biglabel{{font:500 32px "IBM Plex Sans",Helvetica,Arial,sans-serif;fill:#e2ece8}}
.foot{{font:500 20px "IBM Plex Mono",Menlo,monospace;fill:#9fb9b2}}
</style>
<rect class="bg" width="{W}" height="{H}"/>
<rect x="0" y="0" width="{W}" height="8" fill="#f0ad3a"/>
<text x="72" y="80" class="eyebrow">WHAT MY CODE COST</text>
<text x="66" y="212" class="big">{_usd(s["gone"])}</text>
<text x="72" y="268" class="biglabel">of AI work went into code I threw away</text>
<rect x="72" y="306" width="1056" height="26" fill="#3b6b65"/><rect x="72" y="306" width="{1056 * share:.0f}" height="26" fill="#f0ad3a"/>
{rows}
<text x="72" y="606" class="foot">at API list prices, from my own logs</text>
<text x="1128" y="606" class="foot" text-anchor="end">price yours: uvx aimpg price</text>
</svg>
'''


def add_parser(sub) -> None:
    p = sub.add_parser("price", help="what each file and function cost to write with AI, and what the code you threw away cost")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="a repo, or one file in it (default: current folder)")
    p.add_argument("--top", type=int, default=TOP, help=f"rows to show (default {TOP})")
    p.add_argument("--share", type=Path, nargs="?", const=Path("aimpg-price.svg"), default=None, metavar="FILE",
                   help="also write a share card (SVG, plus PNG where possible): totals only, no names")
    p.add_argument("--json", type=Path, default=None, help="also write the numbers as JSON (with file names and commit titles)")


def refresh(days: int = 100) -> None:
    """Bring aimpg's own history up to date from the logs on this machine, as `aimpg report` does."""
    import time

    from aimpg import codex_logs
    from aimpg.attribution import attribute
    from aimpg.logs import iter_log_files, parse_logs
    from aimpg.receipt import task_energy

    parsed = codex_logs.merge(parse_logs(iter_log_files()), codex_logs.parse_codex(codex_logs.iter_files()))
    if parsed.requests:
        now = time.time()
        since = now - days * 86400
        ledger.record(task_energy(attribute(parsed, since, now).tasks), ledger.LEDGER, since)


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
        _git(str(folder), "rev-parse", "--git-dir")  # not a repo: say so before reading any logs
        refresh()
        under = _git(str(folder), "rev-parse", "--show-prefix") if path.is_dir() else ""
        s = summarize(str(folder), under=under)
        if path.is_file():
            name = _git(str(folder), "rev-parse", "--show-prefix") + path.name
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
    if args.share:
        if not s["standing"] + s["gone"]:
            print("\nNo share card: no priced lines here yet.")
            return 0
        from aimpg import card

        svg = args.share.with_suffix(".svg")
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(card_svg(s))
        try:
            png = card.to_png(svg)
        except Exception as exc:  # the card itself is written; a renderer problem must not hide it
            print(f"\n(Couldn't render the PNG: {exc}; the SVG is still written.)")
            png = None
        print(f"\nShare card: {png or svg} (totals only: no repo, file or function names)")
    return 0
