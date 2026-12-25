# Linux stopped asking developers to credit AI. What happened to the credits?

From January 2026 the Linux kernel's documentation asked for an `Assisted-by:` line on patches made with help from an AI tool.
The Maintainers Summit agreed to drop the request on 8 October. [The documentation change](https://github.com/torvalds/linux/commit/1e035297)
was committed on 14 October and reached the main branch on 21 October.

**The same people, before and after.** 196 people credited AI at least once in the 30 days to 8 October, and wrote at least
one more commit in the 30 days from 21 October.

| | Month before | Month after |
|---|---|---|
| Share of their commits crediting AI | 51% | 8% |

156 of the 196 (80%) credited AI in none of their later commits.

**Is that unusual?** Yes. People don't credit AI every month, so some always drop out. The same test at 8 earlier dates gave
30% to 49%, and the share of commits crediting AI moved by between -5 and +14 points. Here it moved by -44.

**What this does not show**

- It does not show that people stopped using AI, or that they are hiding it. It shows that they stopped writing the line.
- About 29 of those who stopped still mentioned an AI tool somewhere in a later commit message, not always as something they used.
- The kernel still asks contributors to describe tool use in the cover letter. Cover letters are emails and mostly don't end up in
  git, so they are not counted here.
- Commits are dated by when they were written. Some written in November were not merged by 25 December, and are missing.
- It is one project, and one month after the change.

**Whole year.** 6,877 of the 101,376 commits written in 2026 and merged by 25 December credit AI, from 1,004 people.

**Reproduce it**

```bash
git clone --bare --filter=tree:0 --single-branch --no-tags --shallow-since=2025-12-25 https://github.com/torvalds/linux.git
uvx aimpg credits linux.git --changed 2026-10-09..2026-10-21
```

`facts.json` holds the numbers as measured on 25 December 2026. The figure of 29 was counted separately, by searching the later commit
messages for AI words.
