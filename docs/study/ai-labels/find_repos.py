"""Step 1 (free): candidate repos and the label pre-filter. Looks at commit messages only, never at outcomes.

    python docs/study/ai-labels/find_repos.py OUT.json

Candidates: the 300 most-starred repos per language that were created before 2025, pushed since
2026-11-01, not archived, not forks, at most 1.5 GB. Pre-filter: at least 5 of the latest 100
commits on the default branch are AI-labelled (aimpg.labels.ai_tool).
"""

import json
import subprocess
import sys
import time
from pathlib import Path

from aimpg import labels

LANGS = ["Python", "TypeScript", "JavaScript", "Go", "Rust", "Java", "C++", "C#", "Ruby", "PHP"]
PAGES = 3  # x 100 repos
MAX_KB = 1_500_000


def gh(*args: str):
    for _ in range(5):
        proc = subprocess.run(["gh", "api", "-X", "GET", *args], capture_output=True, text=True)
        if proc.returncode == 0:
            return json.loads(proc.stdout)
        text = (proc.stderr + proc.stdout).lower()
        if "rate limit" in text or "secondary" in text:
            time.sleep(60)
        elif "409" in text or "404" in text or "empty" in text:
            return None
        else:
            time.sleep(5)
    return None


def main(out: str) -> None:
    repos = json.loads(Path(out).read_text()) if Path(out).exists() else {}
    if not repos:
        for lang in LANGS:
            for page in range(1, PAGES + 1):
                got = gh("search/repositories", "-f", f"q=language:{lang} stars:>1000 created:<2025-01-01 pushed:>2026-11-01 archived:false fork:false",
                         "-f", "sort=stars", "-f", "per_page=100", "-f", f"page={page}") or {}
                for r in got.get("items", []):
                    if r["size"] <= MAX_KB:
                        repos[r["full_name"]] = {"stars": r["stargazers_count"], "language": lang, "size_kb": r["size"],
                                                 "created": r["created_at"][:10], "default_branch": r["default_branch"]}
                time.sleep(2.5)
            print(f"{lang}: {sum(1 for v in repos.values() if v['language'] == lang)}", flush=True)
        Path(out).write_text(json.dumps(repos, indent=1))
    print(f"{len(repos)} candidates", flush=True)
    for i, (name, info) in enumerate(sorted(repos.items())):
        if "labelled_of_latest" in info:
            continue
        commits = gh(f"repos/{name}/commits", "-f", "per_page=100") or []
        n = 0
        for c in commits if isinstance(commits, list) else []:
            who = (c.get("commit") or {}).get("author") or {}
            login = ((c.get("author") or {}).get("login") or "")
            n += labels.ai_tool((c.get("commit") or {}).get("message") or "", f"{who.get('name', '')} {login}", who.get("email") or "") is not None
        info["labelled_of_latest"], info["latest_read"] = n, len(commits) if isinstance(commits, list) else 0
        if i % 50 == 49:
            Path(out).write_text(json.dumps(repos, indent=1))
            print(f"  {i + 1} checked, {sum(1 for v in repos.values() if v.get('labelled_of_latest', 0) >= 5)} pass the pre-filter", flush=True)
        time.sleep(0.75)  # stay under the API's hourly limit
    Path(out).write_text(json.dumps(repos, indent=1))
    print(f"done: {sum(1 for v in repos.values() if v.get('labelled_of_latest', 0) >= 5)} of {len(repos)} pass the pre-filter", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
