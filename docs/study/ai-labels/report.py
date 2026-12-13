"""Step 3 (free): the pre-specified comparison, from the data files run.py wrote.

    python docs/study/ai-labels/report.py DATADIR [OUT.json]
"""

import json
import statistics
import sys
from pathlib import Path

from aimpg import labels

sys.path.insert(0, str(Path(__file__).parent))
from run import MAX_REPOS, included  # noqa: E402


def load(data: str) -> tuple[dict[str, list[dict]], dict[str, dict], list[str]]:
    by_repo, meta, failed = {}, {}, []
    files = [json.loads(p.read_text()) for p in sorted(Path(data).glob("*.json"))]
    for got in sorted(files, key=lambda g: (-g.get("stars", 0), g["repo"])):
        if "error" in got:
            failed.append(got["repo"])
        elif included(got["rows"]) and len(by_repo) < MAX_REPOS:
            by_repo[got["repo"]] = [r for r in got["rows"] if r["code"]]
            meta[got["repo"]] = {k: got.get(k) for k in ("stars", "language", "created", "squash_share", "head", "bots_left_out")}
    return by_repo, meta, failed


def compare(by_repo: dict, outcome=labels.reworked, **kw) -> dict:
    ratio = labels.risk_ratio(by_repo, outcome, **kw)
    ci = labels.interval(by_repo, outcome, **kw) if by_repo else None
    lower, higher, same = labels.directions(by_repo, outcome)
    ai = [r for rows in by_repo.values() for r in rows if r["tool"] is not None]
    other = [r for rows in by_repo.values() for r in rows if r["tool"] is None]
    return {"repos": len(by_repo), "labelled": len(ai), "other": len(other),
            "labelled_rate": sum(map(outcome, ai)) / len(ai) if ai else None, "other_rate": sum(map(outcome, other)) / len(other) if other else None,
            "ratio": ratio, "ci": ci, "lower_in": lower, "higher_in": higher, "same_in": same,
            "verdict": labels.verdict(ratio, ci, lower, higher, same)}


def only(by_repo: dict, keep) -> dict:
    out = {repo: [r for r in rows if keep(repo, r)] for repo, rows in by_repo.items()}
    return {repo: rows for repo, rows in out.items() if any(r["tool"] is not None for r in rows) and any(r["tool"] is None for r in rows)}


def main(data: str, out: str | None = None) -> None:
    by_repo, meta, failed = load(data)
    result = {"repos": meta, "failed": failed, "primary": compare(by_repo)}
    sec = result["secondary"] = {}
    sec["reverted"] = compare(by_repo, lambda r: r["reverted"])
    sec["reworked by a fix-titled commit"] = compare(by_repo, lambda r: labels.reworked(r) and r["fixed"])
    sec["at least 20% deleted in 30 days"] = compare(by_repo, lambda r: labels.reworked(r, share=0.20))
    sec["at least 50% deleted in 30 days"] = compare(by_repo, lambda r: labels.reworked(r, share=0.50))
    sec["at least 30% deleted in 14 days"] = compare(by_repo, lambda r: labels.reworked(r, days=14))
    sec["without fix-titled commits"] = compare(only(by_repo, lambda repo, r: not r["fix"]))
    sec["squash-style repos only"] = compare({k: v for k, v in by_repo.items() if (meta[k]["squash_share"] or 0) >= 0.8})
    sec["other repos"] = compare({k: v for k, v in by_repo.items() if (meta[k]["squash_share"] or 0) < 0.8})
    for label, lo, hi in labels.SIZE_BANDS:
        sec[f"commits with {label}"] = compare(only(by_repo, lambda repo, r, lo=lo, hi=hi: lo <= r["added"] <= hi), strata=lambda row: "all")
    for tool in ("claude", "copilot", "codex", "cursor"):
        sec[f"{tool}-labelled vs other"] = compare(only(by_repo, lambda repo, r, tool=tool: r["tool"] in (None, tool)))
    for lang in sorted({m["language"] for m in meta.values()}):
        sec[f"{lang} repos"] = compare({k: v for k, v in by_repo.items() if meta[k]["language"] == lang})
    result["sizes"] = {"labelled_median_added": statistics.median(r["added"] for rows in by_repo.values() for r in rows if r["tool"] is not None) if by_repo else None,
                       "other_median_added": statistics.median(r["added"] for rows in by_repo.values() for r in rows if r["tool"] is None) if by_repo else None}

    def line(name: str, c: dict) -> str:
        if not c["labelled"] or not c["other"]:
            return f"{name}: no data"
        ci = f"{c['ci'][0]:.2f} to {c['ci'][1]:.2f}" if c["ci"] else "—"
        ratio = f"{c['ratio']:.2f}" if c["ratio"] is not None else "—"
        return (f"{name}: labelled {c['labelled_rate']:.1%} of {c['labelled']:,} | other {c['other_rate']:.1%} of {c['other']:,} | "
                f"ratio {ratio} ({ci}) | repos: lower {c['lower_in']}, higher {c['higher_in']}, same {c['same_in']} | {c['verdict']}")

    print(f"{len(by_repo)} repos included; {len(failed)} could not be read: {failed}")
    print(line("PRIMARY reworked (30% in 30 days)", result["primary"]))
    for name, c in sec.items():
        print(line("  " + name, c))
    if out:
        Path(out).write_text(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:3])
