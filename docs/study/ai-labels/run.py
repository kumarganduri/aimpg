"""Step 2 (free): download each pre-filtered repo's history since 2025-12-01, read it, delete the download.

    python docs/study/ai-labels/run.py CANDIDATES.json WORKDIR DATADIR

Repos are taken in order of stars and the spike's 24 repos are skipped. It stops once 60 repos meet
the inclusion rule (at least 100 AI-labelled and 100 other code commits in the window), which is
checked from counts alone. Downloads are untrusted: only git reads them, nothing in them is run.
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from aimpg import labels

HERE = Path(__file__).parent
SHALLOW_SINCE = "2025-12-01"  # a month before the window, so its first commits have parents with content
WINDOW_START = time.mktime((2026, 1, 1, 0, 0, 0, 0, 0, 0))
MIN_EACH = 100
MAX_REPOS = 60
PREFILTER = 5


def included(rows: list[dict]) -> bool:
    code = [r for r in rows if r["code"]]
    return sum(r["tool"] is not None for r in code) >= MIN_EACH and sum(r["tool"] is None for r in code) >= MIN_EACH


def clone(name: str, dest: Path, home: Path) -> None:
    last = None
    for attempt in range(3):  # the spike lost 4 repos to one-off network errors
        shutil.rmtree(dest, ignore_errors=True)
        try:
            subprocess.run(["git", "clone", "-q", "--single-branch", "--no-tags", f"--shallow-since={SHALLOW_SINCE}",
                            f"https://github.com/{name}.git", str(dest)], check=True, capture_output=True, timeout=1800,
                           env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/opt/homebrew/bin", "HOME": str(home)})
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            last = exc
            time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"clone failed 3 times: {str(getattr(last, 'stderr', b'') or last)[-200:]}")


def main(candidates: str, work: str, data: str) -> None:
    repos = json.loads(Path(candidates).read_text())
    spike = set(json.loads((HERE / "spike" / "repos.json").read_text()))
    queue = sorted((k for k, v in repos.items() if v.get("labelled_of_latest", 0) >= PREFILTER and k not in spike),
                   key=lambda k: (-repos[k]["stars"], k))
    out = Path(data)
    out.mkdir(parents=True, exist_ok=True)
    now = time.time()
    n_in = 0
    print(f"{len(queue)} repos pass the pre-filter and were not in the spike", flush=True)
    for name in queue:
        if n_in >= MAX_REPOS:
            break
        file = out / (name.replace("/", "__") + ".json")
        if file.exists():
            got = json.loads(file.read_text())
        else:
            dest = Path(work) / name.replace("/", "__")
            t = time.time()
            try:
                clone(name, dest, Path(work))
                got = labels.analyze(str(dest), WINDOW_START, now)
                got["head"] = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
            except Exception as exc:  # one unreadable repo must not stop the run; it is listed as a failure
                got = {"error": str(exc)[:300]}
            got.update(repo=name, read_at=now, seconds=round(time.time() - t), **{k: repos[name][k] for k in ("stars", "language", "created")})
            shutil.rmtree(dest, ignore_errors=True)
            file.write_text(json.dumps(got))
        ok = "rows" in got and included(got["rows"])
        n_in += ok
        code = [r for r in got.get("rows", []) if r["code"]]
        print(f"{name:40} {'IN ' if ok else 'out'} labelled {sum(r['tool'] is not None for r in code):5} other {sum(r['tool'] is None for r in code):5}"
              + (f"  ERROR {got['error'][:80]}" if "error" in got else ""), flush=True)
    print(f"done: {n_in} repos included", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
