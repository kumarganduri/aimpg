"""Spike: which popular repos have many commits with an AI co-author line? Costs nothing (GitHub search).

    python spikes/trailers/find_repos.py OUT.json

Candidates are the most-starred repos pushed recently, per language. For each, GitHub's commit
search counts commits since 2026-01-01 whose message has "Co-Authored-By: Claude". That is only a
way to rank candidates; the analysis reads every label from the repos' own history.
"""

import json
import subprocess
import sys
import time

LANGS = ["Python", "TypeScript", "JavaScript", "Go", "Rust"]
PER_LANG = 40
SINCE = "2026-01-01"


def gh(*args: str) -> dict:
    for attempt in range(4):
        proc = subprocess.run(["gh", "api", "-X", "GET", *args], capture_output=True, text=True)
        if proc.returncode == 0:
            return json.loads(proc.stdout)
        if "rate limit" in (proc.stderr + proc.stdout).lower():
            time.sleep(35)
            continue
        time.sleep(3)
    return {}


def main(out: str) -> None:
    repos = {}
    for lang in LANGS:
        got = gh("search/repositories", "-f", f"q=language:{lang} stars:>5000 pushed:>2026-11-01 archived:false fork:false",
                 "-f", "sort=stars", "-f", f"per_page={PER_LANG}")
        for r in got.get("items", []):
            repos[r["full_name"]] = {"stars": r["stargazers_count"], "language": lang, "size_kb": r["size"],
                                     "default_branch": r["default_branch"]}
        time.sleep(2.5)
    print(f"{len(repos)} candidates", flush=True)
    for i, name in enumerate(sorted(repos)):
        got = gh("search/commits", "-f", f'q=repo:{name} "Co-Authored-By: Claude" author-date:>{SINCE}', "-f", "per_page=1")
        repos[name]["claude_labelled"] = got.get("total_count")
        if got.get("total_count"):
            print(f"  {name}: {got['total_count']}", flush=True)
        time.sleep(2.3)  # the search API allows 30 requests a minute
        if i % 20 == 19:
            json.dump(repos, open(out, "w"), indent=1)
    json.dump(repos, open(out, "w"), indent=1)
    print("done", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
