"""Tables for the write-up, from the data files run.py wrote. Free; no model is called.

    python docs/study/ai-labels/results/extras.py DATADIR OUTDIR

Writes repos.csv (each included repo's own numbers, pre-specified) and repos_read.csv (every repo read, with
its counts and whether it met the inclusion rule), and prints one check that was NOT pre-registered:
the primary comparison without openai/openai-python, where the hand check found a release bot counted as Codex.
"""

import csv
import json
import sys
from pathlib import Path

from aimpg import labels

sys.path.insert(0, str(Path(__file__).parent.parent))
from report import compare, load  # noqa: E402
from run import included  # noqa: E402


def main(data: str, out: str) -> None:
    by_repo, meta, _ = load(data)
    with open(Path(out) / "repos.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["repo", "stars", "language", "squash_share", "labelled", "labelled_reworked", "other", "other_reworked", "size_adjusted_ratio", "direction", "head"])
        for repo, rows in by_repo.items():
            ai = [r for r in rows if r["tool"] is not None]
            other = [r for r in rows if r["tool"] is None]
            ratio = labels.risk_ratio({repo: rows})
            direction = "same" if ratio is None or 0.95 <= ratio <= 1.05 else "lower" if ratio < 0.95 else "higher"
            w.writerow([repo, meta[repo]["stars"], meta[repo]["language"], meta[repo]["squash_share"], len(ai), sum(map(labels.reworked, ai)),
                        len(other), sum(map(labels.reworked, other)), "" if ratio is None else f"{ratio:.3f}", direction, meta[repo]["head"]])
    files = [json.loads(p.read_text()) for p in sorted(Path(data).glob("*.json"))]
    with open(Path(out) / "repos_read.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["repo", "stars", "language", "labelled_code_commits", "other_code_commits", "met_inclusion_rule", "in_sample"])
        for got in sorted(files, key=lambda g: (-g.get("stars", 0), g["repo"])):
            code = [r for r in got.get("rows", []) if r["code"]]
            w.writerow([got["repo"], got.get("stars"), got.get("language"), sum(r["tool"] is not None for r in code), sum(r["tool"] is None for r in code),
                        included(got.get("rows", [])), got["repo"] in by_repo])
    without = {k: v for k, v in by_repo.items() if k != "openai/openai-python"}
    c = compare(without)
    tools = {}
    for r in by_repo.get("openai/openai-python", []):
        tools[r["tool"]] = tools.get(r["tool"], 0) + 1
    print("openai/openai-python code commits by tool named:", tools)
    print(f"NOT PRE-REGISTERED, without openai/openai-python: {c['repos']} repos, ratio {c['ratio']:.3f} ({c['ci'][0]:.3f} to {c['ci'][1]:.3f}), "
          f"lower {c['lower_in']}, higher {c['higher_in']}, same {c['same_in']}, {c['verdict']}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
