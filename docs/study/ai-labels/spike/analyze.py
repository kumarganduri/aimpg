"""Spike: do commits with an AI co-author line last as well as the others, in the same repo?

    python spikes/trailers/analyze.py OUT.json REPO [REPO...]

Reads git history only (no logs, no API). For each non-merge commit on the checked-out branch made
between --since and 30 days ago:
  AI-labelled   its message or author names an AI coding tool (a "Co-Authored-By: Claude" line,
                Copilot's coding agent as author, and so on). Unlabelled AI work counts as "other".
  reworked      within 30 days, later commits deleted at least 30% of the meaningful lines it added
                (aimpg's own rule, durable._reworked)
  reverted      a later commit says "This reverts commit <sha>"
Dependency and CI bots are left out of both groups. Commits that add no meaningful line are left out.
"""

import bisect
import json
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

from aimpg import durable, gitkept

DAY = 86400
AI = re.compile(
    r"^\s*co-authored-by:.*\b(claude|copilot|cursor|codex|gemini|devin|aider|openhands|jules|windsurf|cline|opencode|ampcode|sweep)\b"
    r"|generated with \[?claude code|noreply@anthropic\.com|cursoragent@cursor\.com|🤖 generated with", re.I | re.M)
AI_AUTHOR = re.compile(r"copilot-swe-agent|devin-ai-integration|claude\[bot\]|cursor\[bot\]|cursoragent|google-labs-jules|openhands|codex\[bot\]|aider", re.I)
OTHER_BOT = re.compile(r"\[bot\]|dependabot|renovate|github-actions|pre-commit-ci|greenkeeper|snyk-bot|mergify|allcontributors", re.I)
NOT_CODE = re.compile(r"\.(md|mdx|rst|txt|lock|json|ya?ml|toml|svg|png|snap|csv)$|(^|/)(docs?|\.github|changelog|license)", re.I)
TOOL = re.compile(r"\b(claude|copilot|cursor|codex|gemini|devin|aider|openhands|jules)\b", re.I)


def messages(repo: str, since: float) -> dict[str, tuple[str, str, str]]:
    out = subprocess.run(["git", "-C", repo, "log", "HEAD", "--no-merges", f"--since={int(since)}", "--format=%H%x1f%an%x1f%ae%x1f%B%x1e"],
                         capture_output=True, text=True, errors="replace").stdout
    got = {}
    for rec in out.split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) == 4:
            got[parts[0]] = (parts[1], parts[2], parts[3])
    return got


def analyze(repo: str, since: float, now: float) -> dict:
    msgs = messages(repo, since)
    commits = sorted((c for c in gitkept.load_commits(repo, since, refs=["HEAD"], reflog=False) if c.sha in msgs), key=lambda c: c.ts)
    times = [c.ts for c in commits]
    reverts = durable.reverted_shas(repo, since)
    rows = []
    for i, c in enumerate(commits):
        if c.ts > now - 30 * DAY:
            continue  # too new to judge
        name, email, body = msgs[c.sha]
        ai = bool(AI.search(body) or AI_AUTHOR.search(name + " " + email))
        if not ai and OTHER_BOT.search(name + " " + email):
            continue
        added = sum(len(v) for p, v in c.added.items())
        code_added = sum(len(v) for p, v in c.added.items() if not NOT_CODE.search(p))
        if added == 0:
            continue
        later = commits[i + 1:bisect.bisect_right(times, c.ts + durable.MATURE_AFTER)]
        tool = (TOOL.search(body) or TOOL.search(name + " " + email))
        rows.append({"sha": c.sha, "ai": ai, "tool": tool.group(1).lower() if ai and tool else None, "added": added, "code": code_added > 0,
                     "reworked": durable._reworked(c, later), "reverted": c.sha in reverts, "ts": c.ts,
                     "fix": bool(re.match(r"\s*(fix|bug|hotfix|revert)", c.subject, re.I))})
    return {"repo": repo, "rows": rows}


def rate(rows, key):
    return (sum(r[key] for r in rows), len(rows))


def summary(rows: list[dict]) -> dict:
    out = {}
    for label, group in (("ai", [r for r in rows if r["ai"]]), ("other", [r for r in rows if not r["ai"]])):
        out[label] = {"commits": len(group), "reworked": rate(group, "reworked")[0], "reverted": rate(group, "reverted")[0],
                      "median_added": statistics.median(r["added"] for r in group) if group else None}
    return out


def main(out: str, repos: list[str], since: float = time.mktime((2026, 1, 1, 0, 0, 0, 0, 0, 0))) -> None:
    now = time.time()
    results = []
    for repo in repos:
        t = time.time()
        try:
            res = analyze(repo, since, now)
        except Exception as exc:  # one unreadable repo must not stop the spike
            print(f"{Path(repo).name}: failed: {str(exc)[:120]}", flush=True)
            continue
        code = [r for r in res["rows"] if r["code"]]
        s = summary(code)
        res["summary"] = s
        results.append(res)
        a, o = s["ai"], s["other"]
        pct = lambda k, d: f"{d[k] / d['commits']:.0%}" if d["commits"] else "—"
        print(f"{Path(repo).name:22} AI {a['commits']:4} reworked {pct('reworked', a):>4} reverted {pct('reverted', a):>4} median +{a['median_added']} | "
              f"other {o['commits']:5} reworked {pct('reworked', o):>4} reverted {pct('reverted', o):>4} median +{o['median_added']}  ({time.time() - t:.0f}s)", flush=True)
        json.dump(results, open(out, "w"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
