# Linux dropped its AI label on commits. What happened to the credits?

From January 2026 the Linux kernel's documentation asked for an `Assisted-by:` line on patches made with help from an AI tool.
The Maintainers Summit agreed to drop the request on 8 October. [The documentation change](https://github.com/torvalds/linux/commit/1e035297)
was committed on 14 October and reached the main branch on 21 October.

**All commits.** Counting every way of saying it, a label line or a plain sentence such as "An LLM was used to draft this fix":

| Written in | Commits | Say AI helped | With a label line |
|---|---|---|---|
| September | 12,021 | 18% | 18% |
| November | 12,466 | 5% | 2% |
| 1 to 13 December | 4,304 | 7% | 2% |

Sentences were rare before the change. By late November there were more of them than labels, but they replaced only part of what was lost.

**Elsewhere it went up.** Across 463 other popular projects with at least 20 commits in both months, the average share of commits crediting
AI rose from 16% in September to 20% in November (change +4.1 points, 95% interval +2.6 to +5.6). Those are the most-starred projects on
GitHub, counted by credit line: the ones `aimpg credits` recognises, plus a list of rarer ones checked by hand.

**The same people, before and after.** Everyone who said AI helped at least once in the 30 days to 8 October, and wrote at least one
more commit in the 30 days from 21 October:

| | Labels only (`aimpg credits`) | Labels or sentences (`sentences.py`) |
|---|---|---|
| People | 197 | 201 |
| Said it in none of their later commits | 157 (80%) | 142 (71%) |
| The same, at eight earlier dates | 29% to 48% | 30% to 48% |
| Share of their commits saying it, before | 52% | 50% |
| Share of their commits saying it, after | 8% | 12% |

The earlier dates matter: people don't mention AI every month, so some always drop out. This was well above all
eight. It does not depend on a few busy people: without the 20 who committed most, the labels-only result is still 80%.

**What this does not show**

- It does not show that people stopped using AI, or that they are hiding it. It shows that they stopped saying so in the commit.
- The kernel still asks contributors to describe tool use in the cover letter. Cover letters are emails and mostly don't end up in
  git, so they are not counted here.
- Commits are dated by when they were written. Some written in November were not merged by 25 December, and are missing.
- It is one project, and one month after the change.

**Whole year.** 6,989 of the 101,386 commits written in 2026 and merged by 25 December credit AI, from 1,035 people.

**Reproduce it**

```bash
git clone --bare --filter=tree:0 --single-branch --no-tags --shallow-since=2025-12-25 https://github.com/torvalds/linux.git
uvx aimpg credits linux.git --changed 2026-10-09..2026-10-21
```

`sentences.py` adds the plain sentences. `facts.json` and `sentences.json` hold the numbers, from the history as of 25 December 2026, counted with aimpg 0.15.1.
