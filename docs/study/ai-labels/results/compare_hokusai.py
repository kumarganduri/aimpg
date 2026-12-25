"""An outside comparison, added after publication and not pre-registered.

    python docs/study/ai-labels/results/compare_hokusai.py

Hokusai (hokus.ai) publishes a rework report per open-source repo. Fifteen of this study's 60 repos
also have one. For each, its page "Agent PRs that held up" gives the share of merged PRs with and
without an agent signal that were "not mostly rewritten within 30 days", as whole percents, with
the number of PRs in each group. The figures below were read from https://hokus.ai/r/<owner>/<repo>
on 2026-12-25 (their pages were dated 2026-10-01, zed-industries/zed 2026-12-01).

Theirs: merged PRs, "mostly rewritten", any detectable agent signal.
Ours:   commits, 30% or more of added lines deleted, AI label in the commit.
"""

import csv
import math
from pathlib import Path

# repo: (agent PRs that held up %, no-signal PRs that held up %, agent PRs, no-signal PRs)
HOKUSAI = {
    "langgenius/dify": (92, 93, 520, 1777), "zed-industries/zed": (96, 94, 72, 1688), "python/cpython": (97, 95, 296, 1488),
    "pandas-dev/pandas": (99, 97, 556, 261), "milvus-io/milvus": (96, 93, 357, 563), "getsentry/sentry": (92, 90, 1933, 4790),
    "ray-project/ray": (97, 98, 363, 1090), "novuhq/novu": (85, 90, 141, 913), "mattermost/mattermost": (95, 95, 192, 611),
    "sgl-project/sglang": (91, 90, 1013, 3754), "CopilotKit/CopilotKit": (83, 75, 484, 1143), "dotnet/aspnetcore": (96, 92, 55, 429),
    "langfuse/langfuse": (90, 89, 720, 826), "jdx/mise": (94, 94, 677, 831), "onyx-dot-app/onyx": (93, 92, 629, 1459),
}


def spearman(a: list[float], b: list[float]) -> float:
    rank = lambda v: [sorted(v).index(x) for x in v]  # noqa: E731  (no ties in these lists)
    ra, rb, n = rank(a), rank(b), len(a)
    return 1 - 6 * sum((x - y) ** 2 for x, y in zip(ra, rb)) / (n * (n * n - 1))


def pearson(a: list[float], b: list[float]) -> float:
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))


def main() -> None:
    ours = {r["repo"]: {k: int(r[k]) for k in ("labelled", "labelled_reworked", "other", "other_reworked")}
            for r in csv.DictReader((Path(__file__).parent / "repos.csv").open())}
    gaps_o, gaps_t, level_o, level_t = [], [], [], []
    same = nonzero = 0
    print("| Repo | Ours: AI-labelled | Ours: other | Ours: gap | Theirs: agent | Theirs: no signal | Theirs: gap |\n|---|---|---|---|---|---|---|")
    for repo, (held_a, held_n, n_a, n_n) in HOKUSAI.items():
        o = ours[repo]
        ai, other = o["labelled_reworked"] / o["labelled"] * 100, o["other_reworked"] / o["other"] * 100
        gap_o, gap_t = ai - other, (100 - held_a) - (100 - held_n)
        gaps_o.append(gap_o)
        gaps_t.append(gap_t)
        level_o.append((o["labelled_reworked"] + o["other_reworked"]) / (o["labelled"] + o["other"]))
        level_t.append(((100 - held_a) * n_a + (100 - held_n) * n_n) / (n_a + n_n))
        if gap_t:
            nonzero += 1
            same += (gap_o > 0) == (gap_t > 0)
        print(f"| {repo} | {ai:.1f}% | {other:.1f}% | {gap_o:+.1f} | {100 - held_a}% | {100 - held_n}% | {gap_t:+d} |")
    t = [sum(x) for x in zip(*((n_a * (100 - a) / 100, n_a, n_n * (100 - n) / 100, n_n) for a, n, n_a, n_n in HOKUSAI.values()))]
    s = {k: sum(ours[r][k] for r in HOKUSAI) for k in ("labelled", "labelled_reworked", "other", "other_reworked")}
    print(f"\nOurs, the 15 pooled:   AI-labelled {s['labelled_reworked'] / s['labelled']:.1%} of {s['labelled']:,}, other {s['other_reworked'] / s['other']:.1%} of {s['other']:,}")
    print(f"Theirs, the 15 pooled: agent {t[0] / t[1]:.1%} of {t[1]:,.0f}, no signal {t[2] / t[3]:.1%} of {t[3]:,.0f}  (from their whole percents)")
    print(f"Rank correlation of each repo's overall rework rate: {spearman(level_o, level_t):.2f}")
    print(f"Same side in {same} of the {nonzero} repos where their gap is not zero; correlation of the gaps: {pearson(gaps_o, gaps_t):.2f}")


if __name__ == "__main__":
    main()
