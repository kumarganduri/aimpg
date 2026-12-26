"""`aimpg where`: in which folders is AI-labelled work redone most, and which commits lost the most?

`aimpg repo` gives one rate for the whole repo. This splits it by folder, so the number points somewhere:
a folder where AI-labelled commits are reworked far more often than in the rest of the repo is where
missing context, missing tests or an unclear design is costing the most. It also lists the AI-labelled
commits that lost the most lines within 30 days, with the commit that did most of the deleting, so the
reason can be read rather than guessed.

Git history only: no logs, no model, nothing uploaded. Only code files are counted here (`aimpg repo`
counts every line of a code commit), so the overall rate can differ slightly from `aimpg repo`.
"""

from __future__ import annotations

import bisect
import json
import time
from collections import Counter
from pathlib import Path

from aimpg import durable, gitkept, labels
from aimpg.gone import Moves, deletions
from aimpg.repo import NotARepo, _day, _git

DAY = 86400
MIN_FOLDER = 10  # fewer AI-labelled commits than this in a folder: it is counted with the small folders
SPLIT_SHARE = 0.40  # a folder holding more than this share of the AI-labelled commits is split one level deeper
MAX_DEPTH = 4
STANDS_OUT = (1.5, 0.10)  # at least 1.5 times the repo's AI-labelled rate, and at least 10 points above it
MIN_REWORKED = 5  # ... with at least this many reworked commits in the folder, so two unlucky commits do not mark it
TOP = 5
ROWS = 12  # folder rows shown unless --all
CLEANUP_SHARE = 0.25  # one commit did at least this share of all deleting of AI-labelled lines ...
SHALLOW = "This is a shallow clone, so most history is missing. Get the rest with: git fetch --unshallow"
CLEANUP_COMMITS = 3  # ... and deleted lines from at least this many AI-labelled commits: it is named


def pieces(repo: str, since: float, now: float) -> list[dict]:
    """One entry per commit that adds meaningful lines to code files, made between `since` and 30 days
    before `now`: its label, and per code file how many lines it added and how many of those later
    commits deleted within 30 days. Same commits and same rule as labels.analyze."""
    msgs = labels.messages(repo, since)
    commits = sorted((c for c in gitkept.load_commits(repo, since, refs=["HEAD"], reflog=False) if c.sha in msgs), key=lambda c: c.ts)
    times = [c.ts for c in commits]
    out, moves = [], Moves()
    for i, c in enumerate(commits):
        if c.ts > now - 30 * DAY:
            continue
        name, email, body = msgs[c.sha]
        tool = labels.ai_tool(body, name, email)
        if tool is None and labels.is_other_bot(name, email):
            continue
        added = {p: v for p, v in c.added.items() if v and not labels.NOT_CODE.search(p)}
        if not added:
            continue
        gone: Counter = Counter()
        by: Counter = Counter()
        for later, path, _ in deletions(added, c.ts, commits[i + 1:bisect.bisect_right(times, c.ts + 30 * DAY)], 30 * DAY, moves):
            gone[path] += 1
            by[later.sha] += 1
        top = by.most_common(1)
        out.append({"sha": c.sha, "ts": c.ts, "tool": tool, "subject": c.subject,
                    "files": {p: (len(v), gone[p]) for p, v in added.items()},
                    "deleted_by": top[0][0] if top else None, "by": dict(by)})
    subjects = {c.sha: c.subject for c in commits}
    for piece in out:
        piece["deleted_by_subject"] = subjects.get(piece["deleted_by"])
    return out


def _key(path: str, depth: int) -> str:
    """The folder a file is counted in at `depth` levels: 'src/api/' or, for a file that sits higher up, the folder it is in."""
    dirs = path.split("/")[:-1]
    return "/".join(dirs[:depth]) + "/" if dirs else "(top level)"


DIRECT = " (files directly in it)"


def _folders(ps: list[dict]) -> dict[str, str]:
    """file path -> folder name. Starts at top-level folders and splits any folder that holds more than
    SPLIT_SHARE of the AI-labelled commits one level deeper, so one big `src/` does not hide everything."""
    ai = [p for p in ps if p["tool"] is not None] or ps
    depth = {path: 1 for p in ps for path in p["files"]}
    split: set[str] = set()
    for _ in range(MAX_DEPTH - 1):
        count: Counter = Counter()
        for p in ai:
            count.update({_key(path, depth[path]) for path in p["files"]})
        big = {k for k, n in count.items() if n > SPLIT_SHARE * len(ai) and k != "(top level)"}
        grew = False
        for path, d in depth.items():
            if _key(path, d) in big and len(path.split("/")) - 1 > d:
                split.add(_key(path, d))
                depth[path] = d + 1
                grew = True
        if not grew:
            break
    names = {path: _key(path, d) for path, d in depth.items()}
    return {path: name + DIRECT if name in split else name for path, name in names.items()}


def _reworked(added: int, gone: int) -> bool:
    return added > 0 and gone / added >= durable.REWORK_SHARE


def _blank() -> dict:
    return {"commits": 0, "reworked": 0, "lines": 0, "lines_gone": 0}


def _add(group: dict, added: int, gone: int) -> None:
    group["commits"] += 1
    group["reworked"] += _reworked(added, gone)
    group["lines"] += added
    group["lines_gone"] += gone


def summarize(repo: str, days: int = 365, now: float | None = None) -> dict:
    """The numbers `aimpg where` prints."""
    now = time.time() if now is None else now
    top = _git(repo, "rev-parse", "--show-toplevel")
    if not _git(top, "rev-list", "-n", "1", "--all"):
        raise NotARepo("this repo has no commits yet")
    since = now - days * DAY
    ps = pieces(top, since, now)
    folder_of = _folders(ps)
    total = {"labelled": _blank(), "other": _blank()}
    folders: dict[str, dict] = {}
    worst = []
    for p in ps:
        side = "labelled" if p["tool"] is not None else "other"
        added, gone = sum(a for a, _ in p["files"].values()), sum(g for _, g in p["files"].values())
        _add(total[side], added, gone)
        per: dict[str, list[int]] = {}
        for path, (a, g) in p["files"].items():
            cell = per.setdefault(folder_of[path], [0, 0])
            cell[0] += a
            cell[1] += g
        for name, (a, g) in per.items():
            _add(folders.setdefault(name, {"folder": name, "labelled": _blank(), "other": _blank()})[side], a, g)
        if side == "labelled" and _reworked(added, gone):
            worst.append({"sha": p["sha"], "day": _day(p["ts"]), "tool": p["tool"], "subject": p["subject"], "added": added, "gone": gone,
                          "folder": max(per, key=lambda k: per[k][1]), "deleted_by": p["deleted_by"], "deleted_by_subject": p["deleted_by_subject"]})
    rate = total["labelled"]["reworked"] / total["labelled"]["commits"] if total["labelled"]["commits"] else None
    cleanup = _cleanup([p for p in ps if p["tool"] is not None])
    rows = sorted(folders.values(), key=lambda f: (-(f["labelled"]["reworked"] / f["labelled"]["commits"] if f["labelled"]["commits"] else -1), f["folder"]))
    for f in rows:
        n = f["labelled"]["commits"]
        r = f["labelled"]["reworked"] / n if n else 0.0
        high = bool(rate is not None and n >= MIN_FOLDER and f["labelled"]["reworked"] >= MIN_REWORKED
                    and r >= STANDS_OUT[0] * rate and r - rate >= STANDS_OUT[1])
        m = f["other"]["commits"]
        busy = m >= MIN_FOLDER and f["other"]["reworked"] / m > r - STANDS_OUT[1]  # the other commits there are redone about as often
        f["stands_out"], f["busy"] = high and not busy, high and busy
    return {"repo": Path(top).name, "from": since, "to": now - 30 * DAY, "days": days,
            "shallow": _git(top, "rev-parse", "--is-shallow-repository") == "true",
            "labelled": total["labelled"], "other": total["other"], "folders": rows,
            "worst": sorted(worst, key=lambda w: -w["gone"])[:TOP], "cleanup": cleanup}


def _cleanup(ai: list[dict]) -> dict | None:
    """When one commit did a large share of all the deleting of AI-labelled lines (a rewrite, a removed
    feature, a moved folder): that commit, its share, and the repo's rate with its deletions set aside."""
    by: Counter = Counter()
    hit: Counter = Counter()
    for p in ai:
        by.update(p["by"])
        hit.update(p["by"].keys())
    gone = sum(by.values())
    if not gone:
        return None
    sha, lines = by.most_common(1)[0]
    if lines / gone < CLEANUP_SHARE or hit[sha] < CLEANUP_COMMITS:
        return None
    without = _blank()
    for p in ai:
        added, g = sum(a for a, _ in p["files"].values()), sum(g for _, g in p["files"].values())
        _add(without, added, g - p["by"].get(sha, 0))
    subject = next(p["deleted_by_subject"] for p in ai if p["deleted_by"] == sha) if any(p["deleted_by"] == sha for p in ai) else None
    return {"sha": sha, "subject": subject, "lines": lines, "share": lines / gone, "commits": hit[sha], "without": without}


def _rate(g: dict) -> str:
    return f"{g['reworked'] / g['commits']:.1%} ({g['reworked']:,} of {g['commits']:,})" if g["commits"] else "—"


def _short(text: str | None, n: int) -> str:
    text = text or ""
    return text if len(text) <= n else text[:n - 1] + "…"


def render(s: dict) -> str:
    out = [f"WHERE AI-LABELLED WORK IS REDONE IN {s['repo']}",
           f"Code commits from {_day(s['from'])} to {_day(s['to'])}. Newer ones are too new to judge.", ""]
    if not s["labelled"]["commits"]:
        out += ["No code commit in that period carries an AI tool's label, so there is nothing to place.",
                "(Many people use these tools without a label.)", *([SHALLOW] if s["shallow"] else []), ""]
        return "\n".join(out)
    others = s["other"]["commits"] > 0
    out += ["  \"Reworked\": within 30 days, later commits deleted 30% or more of the code lines the commit added",
            "  (in a folder's row: of the lines it added in that folder). `aimpg repo` also counts docs and config lines in",
            "  the same commits, so its rate can differ a little.", "",
            f"  Whole repo, AI-labelled   {_rate(s['labelled'])}"]
    out += [f"  Whole repo, other         {_rate(s['other'])}"] if others else []
    out += [""]
    big = [f for f in s["folders"] if f["labelled"]["commits"] >= MIN_FOLDER]
    small = [f for f in s["folders"] if 0 < f["labelled"]["commits"] < MIN_FOLDER]
    if big:
        width = min(44, max(len(f["folder"]) for f in big) + 2)
        out += [f"  BY FOLDER  (most reworked first; folders with at least {MIN_FOLDER} AI-labelled commits)",
                f"    {'Folder':<{width}}{'AI-labelled, reworked':<24}" + (f"{'Other, reworked':<24}" if others else "")]
        shown = big if s.get("all") else big[:ROWS]
        for f in shown:
            out += [f"    {_short(f['folder'], width - 2):<{width}}{_rate(f['labelled']):<24}" + (f"{_rate(f['other']):<24}" if others else "")
                    + ("◀ stands out" if f["stands_out"] else "busy for everyone" if f["busy"] else "")]
        if len(big) > len(shown):
            rest = {k: sum(f["labelled"][k] for f in big[len(shown):]) for k in ("commits", "reworked")}
            out += [f"    {len(big) - len(shown):,} more folders below these, together: {_rate(rest)}   (--all lists them)"]
    if small:
        lump = {k: sum(f["labelled"][k] for f in small) for k in ("commits", "reworked")}
        out += [f"    {len(small):,} smaller folder{'s' if len(small) != 1 else ''} (fewer than {MIN_FOLDER} AI-labelled commits each), together: {_rate(lump)}"]
    if not big:
        out += [f"  No folder has {MIN_FOLDER} or more AI-labelled commits yet, so there is no folder-by-folder view."]
    out += [""]
    marked = [f for f in big if f["stands_out"]]
    if marked:
        out += [f"  \"Stands out\": AI-labelled commits there are reworked at least {STANDS_OUT[0]:g} times as often as in the whole repo and",
                f"  at least {STANDS_OUT[1] * 100:.0f} points more, with {MIN_REWORKED} or more reworked commits"
                + (", and the other commits there are not reworked as often." if others else "."), ""]
    elif big:
        out += ["  No folder stands out: AI-labelled work is reworked at a similar rate across the repo.", ""]
    c = s["cleanup"]
    if c:
        out += [f"  ONE COMMIT DID {c['share']:.0%} OF THE DELETING",
                f"    {c['sha'][:8]}  {_short(c['subject'], 84)}",
                f"    It deleted {c['lines']:,} lines from {c['commits']:,} AI-labelled commits. That is usually a rewrite or a removed feature,",
                f"    not {c['commits']:,} separate mistakes. Setting it aside, AI-labelled commits were reworked {_rate(c['without'])}.", ""]
    if s["worst"]:
        out += ["  AI-LABELLED COMMITS THAT LOST THE MOST LINES WITHIN 30 DAYS"]
        for w in s["worst"]:
            out += [f"    {w['sha'][:8]}  {w['day']}  {w['gone']:,} of {w['added']:,} lines gone ({w['gone'] / w['added']:.0%}), mostly in {w['folder']}",
                    f"              {_short(w['subject'], 88)}"]
            if w["deleted_by"]:
                out += [f"              deleted mostly by {w['deleted_by'][:8]}  {_short(w['deleted_by_subject'], 70)}"]
        out += ["", "  To see what replaced a commit's lines:  git show <the \"deleted mostly by\" commit>", ""]
    out += ["What to do with this",
            "  - Read the commits above before changing anything: the reason is in the diff, not in the rate.",
            "  - Work redone because the agent lacked context (conventions, where things live, what not to touch) is",
            "    what an instructions file or a folder-level CLAUDE.md / AGENTS.md can fix. Check later with: aimpg rules",
            "  - Work redone because the design changed is not the agent's doing, and no instruction prevents it.",
            "How to read this",
            "  - \"Reworked\" is not \"wrong\". Deleting lines can be normal iteration, and a young folder is reworked a lot.",
            "  - Lines moved to another file are followed there, not counted as deleted. Moves of a few short lines are missed.",
            "  - A folder with a few dozen commits is a small sample: a gap of several points can be chance.",
            "  - Labels undercount AI use: unlabelled AI work sits in \"other\"." if others else
            "  - Every code commit here is AI-labelled, so there are no other commits to compare a folder with."]
    if s["shallow"]:
        out += ["  - This is a shallow clone, so some history is missing. For the full picture: git fetch --unshallow"]
    return "\n".join(out) + "\n"


def add_parser(sub) -> None:
    p = sub.add_parser("where", help="in any git repo: which folders have AI-labelled commits reworked most, and which commits lost the most?")
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="the repo (default: current folder)")
    p.add_argument("--days", type=int, default=365, help="how far back to read (default 365)")
    p.add_argument("--all", action="store_true", help=f"list every folder (default: the {ROWS} most reworked)")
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
    print(render({**summary, "all": args.all}), end="")
    if args.json:
        args.json.write_text(json.dumps(summary, indent=1))
    return 0
