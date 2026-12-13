"""Spike: download each repo's history since 2026-01-01, analyze it, delete the download.

    python spikes/trailers/run_spike.py SHORTLIST.json WORKDIR OUT.json

Repos are untrusted downloads: only git reads them, nothing in them is run.
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import analyze  # noqa: E402

SINCE = "2025-12-01"  # a month before the window, so the first commits have a parent with content


def main(shortlist: str, work: str, out: str) -> None:
    repos = json.load(open(shortlist))
    chosen = sorted(k for k, v in repos.items() if v["created"] < "2025-01-01" and v["commits_since_jan"]
                    and 0.05 <= v["claude_labelled"] / v["commits_since_jan"] <= 0.80)
    print(f"{len(chosen)} repos", flush=True)
    results = json.load(open(out)) if Path(out).exists() else {}
    since = time.mktime((2026, 1, 1, 0, 0, 0, 0, 0, 0))
    for name in chosen:
        if name in results:
            continue
        dest = Path(work) / name.replace("/", "__")
        shutil.rmtree(dest, ignore_errors=True)
        t = time.time()
        try:
            subprocess.run(["git", "clone", "-q", "--single-branch", "--no-tags", f"--shallow-since={SINCE}",
                            f"https://github.com/{name}.git", str(dest)], check=True, capture_output=True, timeout=1500,
                           env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/opt/homebrew/bin", "HOME": str(Path(work))})
            res = analyze.analyze(str(dest), since, time.time())
            code = [r for r in res["rows"] if r["code"]]
            results[name] = {"rows": res["rows"], "summary": analyze.summary(code)}
            a, o = results[name]["summary"]["ai"], results[name]["summary"]["other"]
            pct = lambda k, d: f"{d[k] / d['commits']:.0%}" if d["commits"] else "—"
            print(f"{name:34} AI {a['commits']:5} reworked {pct('reworked', a):>4} | other {o['commits']:5} reworked {pct('reworked', o):>4}  "
                  f"({time.time() - t:.0f}s)", flush=True)
        except Exception as exc:
            results[name] = {"error": str(exc)[:300]}
            print(f"{name}: failed: {str(exc)[:160]}", flush=True)
        shutil.rmtree(dest, ignore_errors=True)
        json.dump(results, open(out, "w"))
    print("done", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
