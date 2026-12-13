# Do AI-labelled commits last? Pre-registration (FROZEN 2026-12-13)

Written and committed **before any repo of the main sample was analyzed** (git history shows the date). Nothing below changes afterwards. Deviations, if any, are reported as deviations.

This is an observational study of public git history. It costs nothing to run: no model is called.

## Question
In established open-source projects, are commits that carry an AI coding tool's label rewritten or reverted more often, less often or about as often as the other commits in the same repo?

## What a label is, and what this can and can't say
- **AI-labelled:** the commit's message has a co-author or "generated with" line naming an AI coding tool, or the tool is the commit's author (`aimpg.labels.ai_tool`; tools: Claude, Copilot, Cursor, Codex, Gemini, Devin, Aider, OpenHands, Jules, Windsurf, Cline, opencode, Amp).
- **Other:** every other commit, except dependency and CI bots, which are left out.
- **Labels undercount AI use.** Many people use these tools without a label, so the "other" group contains AI-assisted work. Every result is about *labelled* commits. A difference found here is smaller than the true difference between AI-assisted and unassisted work; no difference found here does not prove there is none.
- **This is not an experiment.** People choose when to use a tool and when to label. Labelled commits may differ in task, author and review. The comparison adjusts for repo and commit size, nothing else.

## The exploratory spike (already seen)
A spike on 24 repos (18 analyzed) suggested no clear difference: AI-labelled commits were reworked 0.93 times as often as the others (95% interval 0.78 to 1.06), lower in 10 repos and higher in 5. Its repos, scripts and summary are in `spike/`. **Those 24 repos are not in the main sample.**

## Repos (chosen by rule; the rule looks at commit messages and counts only, never at outcomes)
1. **Candidates** (`find_repos.py`): for each of Python, TypeScript, JavaScript, Go, Rust, Java, C++, C#, Ruby and PHP, the 300 most-starred repos with more than 1,000 stars that were created before 2025-01-01, pushed since 2026-11-01, not archived, not forks, and at most 1.5 GB.
2. **Pre-filter:** at least 5 of the latest 100 commits on the default branch are AI-labelled.
3. **Order:** by stars, most first; the spike's 24 repos are skipped.
4. **Inclusion** (`run.py`): in the window below, at least 100 AI-labelled and at least 100 other *code commits*.
5. **Size of the sample:** the first 60 repos, in that order, that meet the inclusion rule. Fewer if fewer qualify.
6. A repo that can't be downloaded after 3 tries is listed as failed and skipped.

## Commits
- The default branch as downloaded (history since 2025-12-01), non-merge commits only.
- **Window:** committed on or after 2026-01-01 and at least 30 days before the run.
- **Code commit:** adds at least one meaningful line (6 or more characters after trimming, aimpg's existing rule) to a file that is not documentation, data or a lock file (`aimpg.labels.NOT_CODE`).

## Outcomes
- **Reworked (primary):** within 30 days, later commits on the branch deleted at least 30% of the meaningful lines the commit added. This is aimpg's working-change rule.
- **Reverted:** a later commit says "This reverts commit <sha>".

## Primary analysis
- The ratio of the reworked rate of AI-labelled commits to that of the others, comparing like with like: a Mantel-Haenszel risk ratio over strata of repo × commit size (1 to 20, 21 to 100, more than 100 added meaningful lines).
- **Interval:** 95%, from 4,000 resamples of whole repos (seed 0).
- **Direction by repo:** each repo's own size-adjusted ratio; below 0.95 is "lower", above 1.05 "higher", otherwise "same".

## What will be stated (fixed here)
- **"Reworked less often"** or **"reworked more often":** the interval excludes 1 **and** the direction holds in at least 70% of the repos.
- **"About the same":** the interval lies within 0.80 to 1.25.
- **Otherwise "not shown"**, with the ratio and its interval.

## Also reported (never a headline)
- Reverted; reworked by a commit titled as a fix.
- Other thresholds: at least 20% or 50% deleted in 30 days; at least 30% in 14 days.
- Without commits titled as fixes.
- Repos where at least 80% of commit titles end with a pull-request number (squash-style), and the rest.
- By commit size, by tool (Claude, Copilot, Codex, Cursor) and by language.
- Median commit size in each group, and each repo's own numbers.

## Checks before the results are read
- **The label detector, by hand:** 100 random AI-labelled and 100 random other commit messages from the main sample are read. Reported: how many labels are wrong, and how many "other" messages plainly say an AI tool wrote them.
- Messages are read for this check; outcomes are not.

## Published
The candidate list, every included repo's commit rows (commit id, tool named, lines added, shares deleted, flags), the failures, and the scripts. `report.py DATADIR` recomputes every number.

## Limits known in advance
- Labels undercount AI use, and who labels is not random (see above).
- "Reworked" is not "wrong": deleting lines can be normal iteration. Repos that keep work-in-progress commits show high rework for both groups.
- Line matching is by exact text, so moved or reformatted lines can count as deleted.
- Squash-merged pull requests keep only one commit's labels; a label on any commit of the pull request may or may not survive.
- Popular, established repos only. Nothing here speaks for private codebases.
- Only what survives review reaches the default branch. Rejected AI work is invisible.

## Disclosure
aimpg is built by one developer using Claude Code. The author has no affiliation with any tool vendor and receives nothing from them. Claude is one of the tools whose labels are counted.
