"""aimpg's own history: what each AI-assisted commit cost, kept beyond Claude Code's logs.

Claude Code deletes transcripts after 30 days by default, but a commit can only
be called durable after 30 days. So every report records a small line per
commit in ~/.aimpg/ledger.json: cost, energy range, request count. Never
prompts, code or diffs. Re-running is safe: a commit's record is replaced
only by one with at least as many requests, so deleted logs never shrink it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

LEDGER = Path.home() / ".aimpg" / "ledger.json"


def load(path: Path | None = None) -> dict[str, dict]:
    path = path or LEDGER  # looked up at call time so tests can point it elsewhere
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def key(repo: str, sha: str) -> str:
    return f"{repo}|{sha}"


def record(energies, path: Path | None = None) -> int:
    """Upsert one line per commit from receipt.task_energy(...). Returns how many changed."""
    path = path or LEDGER
    data = load(path)
    changed = 0
    now = time.time()
    for e in energies:
        t = e.task
        if not (t.requests or t.lead_up):
            continue
        requests = round(sum(t.weights) + sum(t.lead_up_weights))  # a split session counts once in all
        seen = len(t.requests) + len(t.lead_up)  # unweighted: doesn't shrink when a session is split further
        k = key(t.repo, t.sha)
        old = data.get(k)
        said = t.said or (old or {}).get("said", "")  # read once, kept after the logs are gone
        if old and old.get("seen_requests", old.get("requests", 0)) > seen:
            if said and not old.get("said"):
                old["said"] = said
                changed += 1
            continue  # logs were cleaned up since: keep the fuller record
        data[k] = {
            "repo": t.repo,
            "sha": t.sha,
            "ts": t.ts,
            "subject": t.subject,
            "author": t.author,
            "requests": requests,
            "seen_requests": seen,
            "usd": round(e.usd + e.lead_up_usd, 4),
            "wh_low": round(e.total.low, 3),
            "wh_high": round(e.total.high, 3),
            "first_seen": (old or {}).get("first_seen", now),
        }
        if said:  # what the agent's closing message said: "done" | "not_done" | "none" (the class only, never the text)
            data[k]["said"] = said
        changed += old != data[k]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)
    return changed
