"""aimpg's own history: what each AI-assisted commit cost, kept beyond Claude Code's logs.

Claude Code deletes transcripts after 30 days by default, but a commit can only
be called durable after 30 days. So every report records a small line per
commit in ~/.aimpg/ledger.json: cost, energy range, request count. Never
prompts, code or diffs. Re-running is safe: a commit's record is replaced
only by one with at least as many requests, so deleted logs never shrink it.

A later run can also give the same requests to another commit: you commit by
hand in the middle of a session, run a report, and then the agent commits. Both
records would count the same money, so the older one is marked "moved_to" and
left out from then on. It stays in the file.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

LEDGER = Path.home() / ".aimpg" / "ledger.json"
SAMPLE = 12  # request ids kept per commit, scrambled and shortened: enough to see where its requests went


def _read(path: Path) -> dict[str, dict]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def load(path: Path | None = None) -> dict[str, dict]:
    """The records that count: one per commit, without those whose requests turned out to belong to another."""
    return {k: r for k, r in _read(path or LEDGER).items() if not r.get("moved_to")}  # LEDGER looked up at call time, for tests


def _mark(request_id: str) -> str:
    return hashlib.sha1(request_id.encode()).hexdigest()[:10]


def _find_moved(data: dict[str, dict], energies: list, since: float | None) -> int:
    """Mark records this run did not see whose requests it gave to another commit. Requests that are in no log any more
    say nothing, so a record is never dropped because Claude Code deleted its logs."""
    from aimpg.cost import usage_cost

    seen = {key(e.task.repo, e.task.sha) for e in energies}
    owner: dict[str, str] = {}
    calls: dict[str, list[tuple[float, str, float]]] = defaultdict(list)  # repo -> (when, commit it belongs to now, dollars)
    for e in energies:
        k = key(e.task.repo, e.task.sha)
        for q in [*e.task.requests, *e.task.lead_up]:
            owner[_mark(q.id)] = k
            calls[e.task.repo].append((q.ts, k, usage_cost(q.usage, q.model) or 0.0))
    covered = min((e.task.ts for e in energies), default=float("inf")) if since is None else since  # commits before it were not looked at
    before: dict[str, float] = {}  # repo -> time of the commit before, among all records
    changed = 0
    for k, rec in sorted(data.items(), key=lambda x: x[1].get("ts", 0)):
        start = before.get(rec["repo"], 0.0)
        before[rec["repo"]] = rec["ts"]
        if k in seen:
            changed += rec.pop("moved_to", None) is not None  # its requests came back: count it again
            continue
        if rec.get("moved_to") or rec["ts"] < covered:
            continue
        if rec.get("sample"):
            now = Counter(owner[m] for m in rec["sample"] if m in owner)
            if sum(now.values()) * 2 <= len(rec["sample"]):
                continue
        else:  # recorded before samples were kept: the requests between the commit before and this one
            now = Counter()
            for ts, k2, usd in calls.get(rec["repo"], ()):
                if start < ts <= rec["ts"]:
                    now[k2] += usd
            if not now or sum(now.values()) < 0.8 * rec.get("usd", 0):
                continue
        rec["moved_to"] = now.most_common(1)[0][0].rsplit("|", 1)[-1]
        changed += 1
    return changed


def key(repo: str, sha: str) -> str:
    return f"{repo}|{sha}"


def record(energies, path: Path | None = None, since: float | None = None) -> int:
    """Upsert one line per commit from receipt.task_energy(...). Returns how many changed. `since`: the start of the period
    the energies cover; only records inside it can turn out to have moved."""
    path = path or LEDGER
    data = _read(path)
    energies = list(energies)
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
        sample = sorted(_mark(q.id) for q in [*t.requests, *t.lead_up])[:SAMPLE]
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
            "sample": sample,
        }
        if said:  # what the agent's closing message said: "done" | "not_done" | "none" (the class only, never the text)
            data[k]["said"] = said
        changed += old != data[k]
    changed += _find_moved(data, energies, since)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)
    return changed
