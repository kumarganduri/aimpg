# Do AI-labelled commits last? Results

**Short answer: about the same.** In 60 popular open-source projects, commits that carry an AI coding tool's label were reworked slightly less often than the other commits in the same project. The gap is about 7%, which is inside the range the [pre-registration](../PREREGISTRATION.md) fixed in advance as too small to matter.

The method was frozen in commit `9b2955b` on 2026-12-13, before any repo of this sample was analyzed. The run, the hand check and this report were done the same day. Nothing here cost money: no model was called to produce the numbers.

## What was compared
- **AI-labelled:** the commit message has a co-author or "generated with" line naming an AI coding tool, or the tool is the commit's author.
- **Other:** every other commit, with dependency and CI bots left out (11,015 bot commits were left out).
- **Reworked:** within 30 days, later commits deleted at least 30% of the lines the commit added.
- **Commits:** code commits on the default branch, from 2026-01-01 to 30 days before the run.

## Primary result

| | Code commits | Reworked within 30 days |
|---|---|---|
| AI-labelled | 41,342 | 23.7% |
| Other | 129,679 | 25.2% |

- **Ratio, comparing like with like** (same repo, same size of commit): **0.93**, 95% interval 0.88 to 0.98.
- **By repo:** lower in 33, higher in 18, about the same in 9.
- **Statement by the frozen rule: "about the same".** The whole interval lies within 0.80 to 1.25. The interval does exclude 1, so the small difference is unlikely to be chance, but "reworked less often" also needed the same direction in at least 70% of the repos, and it holds in 33 of 60 (55%).

## The sample
- **Candidates:** 2,859 repos from the top of GitHub's star lists in ten languages. 925 passed the label pre-filter (at least 5 of the latest 100 commits labelled).
- **Read:** 184 repos, in order of stars, skipping the spike's 24. The run stopped when 60 met the inclusion rule (at least 100 AI-labelled and 100 other code commits). No download failed.
- **Languages of the 60** (GitHub's main language for the repo): TypeScript 22, Python 20, Rust 7, Go 4, C++ 2, C# 2, Java 2, Ruby 1. No JavaScript or PHP repo qualified.
- **Commit size:** the median AI-labelled commit adds 63 meaningful lines; the median other commit adds 47.

## The label detector, checked by hand
200 random commit messages from the sample were read before the results were. **The reading was done by Claude (the AI assistant used to build aimpg), not by a person.** The record is in [handcheck.csv](handcheck.csv).

- **100 AI-labelled: 1 wrong.** A release commit in openai/openai-python has the bot `openai-sdks[bot]` as co-author, and the detector's address rule read "openai" as Codex. The other 99 carry a genuine co-author line or agent author.
- **100 other: 5 plainly say an AI tool wrote or helped**, in wording the detector does not look for: `Assisted-by: Claude…` (2), `Co-authored-by-agent: Codex` (1), "AI-assisted — Tool: Codex" (1), and one that says Claude was used in its description. 2 more come from accounts that look like agents, though the message does not say so.

What this means:
- **The "other" group contains AI-assisted commits** that say so, about 5% in this sample, on top of the unlabelled AI use no one can see. That pushes the two groups together, as the pre-registration warned.
- **The address rule is too loose.** It matches any co-author address containing "openai", "anthropic", "cursor" or "devin", so a bot or a person with such an address is counted as the tool. In openai/openai-python, 120 of the 122 labelled commits are named "codex" by the detector, and many may be that release bot.

## One check that was not pre-registered
Because of that finding, the primary comparison was repeated without openai/openai-python: **0.93 (0.88 to 0.98)** over 59 repos, lower in 32, higher in 18, same in 9. The statement is unchanged. `extras.py` prints this.

## Also reported (pre-specified; none is a headline)

| | Repos | AI-labelled | Other | Ratio (95% interval) | Repos lower / higher / same | Statement |
|---|---|---|---|---|---|---|
| Reverted | 60 | 0.3% of 41,342 | 0.3% of 129,679 | 0.81 (0.63 to 1.04) | 24 / 10 / 26 | not shown |
| Reworked by a fix-titled commit | 60 | 11.1% of 41,342 | 10.0% of 129,679 | 0.99 (0.90 to 1.08) | 33 / 22 / 5 | about the same |
| At least 20% deleted in 30 days | 60 | 29.8% of 41,342 | 31.1% of 129,679 | 0.94 (0.90 to 0.98) | 30 / 23 / 7 | about the same |
| At least 50% deleted in 30 days | 60 | 16.7% of 41,342 | 18.6% of 129,679 | 0.90 (0.83 to 0.98) | 34 / 20 / 6 | about the same |
| At least 30% deleted in 14 days | 60 | 17.1% of 41,342 | 18.2% of 129,679 | 0.91 (0.86 to 0.96) | 34 / 21 / 5 | about the same |
| Without fix-titled commits | 60 | 24.7% of 26,701 | 25.3% of 91,191 | 0.93 (0.87 to 1.00) | 31 / 19 / 10 | about the same |
| Squash-style repos only | 36 | 18.7% of 23,785 | 21.0% of 77,617 | 0.94 (0.88 to 1.01) | 18 / 12 / 6 | about the same |
| The other repos | 24 | 30.5% of 17,557 | 31.5% of 52,062 | 0.92 (0.83 to 1.00) | 15 / 6 / 3 | about the same |
| Commits with 1 to 20 added lines | 60 | 26.5% of 11,207 | 28.3% of 43,941 | 0.90 (0.83 to 0.95) | 34 / 19 / 7 | about the same |
| Commits with 21 to 100 | 60 | 22.5% of 13,927 | 23.3% of 42,661 | 0.92 (0.85 to 0.99) | 32 / 21 / 7 | about the same |
| Commits with more than 100 | 60 | 22.7% of 16,208 | 24.0% of 43,077 | 0.96 (0.90 to 1.04) | 32 / 25 / 3 | about the same |
| Claude-labelled vs other | 60 | 24.1% of 31,597 | 25.2% of 129,679 | 0.94 (0.87 to 1.00) | 38 / 17 / 5 | about the same |
| Copilot-labelled vs other | 48 | 21.0% of 2,269 | 24.9% of 116,031 | 1.01 (0.91 to 1.13) | 30 / 17 / 1 | about the same |
| Codex-labelled vs other | 21 | 23.9% of 902 | 25.2% of 67,460 | 0.90 (0.62 to 1.41) | 15 / 5 / 1 | not shown |
| Cursor-labelled vs other | 41 | 24.2% of 5,434 | 26.2% of 113,662 | 0.84 (0.73 to 1.05) | 25 / 13 / 3 | not shown |

Reading these:
- **Every definition of "reworked" points the same way:** ratios from 0.90 to 0.99.
- **Reverted commits are rare in both groups** (0.3%), and the comparison is not settled.
- **By tool:** Claude labels are most of the sample (31,597 commits). Cursor and Codex have intervals too wide to say anything, and the Codex numbers include the mislabelled bot commits above.
- **Added 2026-12-21, after publication:** the detector credited a commit signed by Aider to the model named after it, so `Co-authored-by: aider (gemini/…)` counted as Gemini, and one naming a Claude model as Claude. Such commits were counted as AI-labelled either way, so the primary result is not affected. The per-tool rows may include some Aider commits; the stored data has no commit messages, so they cannot be counted (across all 184 repos read, 0 commits were credited to Aider and 374 to Gemini). Fixed in the tool in [#22](https://github.com/kumarganduri/aimpg/pull/22).

### By language
Most languages have very few repos here, so these say little. A statement in this table for a language with one or two repos should not be quoted.

| | Repos | AI-labelled | Other | Ratio (95% interval) | Repos lower / higher / same | Statement |
|---|---|---|---|---|---|---|
| C# repos | 2 | 15.2% of 623 | 9.9% of 1,489 | 1.09 (0.86 to 1.11) | 1 / 1 / 0 | about the same |
| C++ repos | 2 | 26.9% of 551 | 20.2% of 1,558 | 1.28 (0.81 to 1.74) | 1 / 1 / 0 | not shown |
| Go repos | 4 | 12.6% of 2,155 | 14.4% of 5,284 | 0.82 (0.76 to 0.97) | 3 / 1 / 0 | reworked less often |
| Java repos | 2 | 4.7% of 234 | 7.1% of 3,890 | 0.68 (0.35 to 0.86) | 2 / 0 / 0 | reworked less often |
| Python repos | 20 | 19.5% of 14,942 | 21.6% of 54,576 | 0.92 (0.83 to 1.04) | 12 / 6 / 2 | about the same |
| Ruby repos | 1 | 7.7% of 222 | 8.9% of 1,958 | 0.89 (0.89 to 0.89) | 1 / 0 / 0 | reworked less often |
| Rust repos | 7 | 21.1% of 3,860 | 23.7% of 16,125 | 0.92 (0.76 to 1.04) | 4 / 1 / 2 | not shown |
| TypeScript repos | 22 | 29.4% of 18,755 | 34.4% of 44,799 | 0.93 (0.86 to 1.01) | 9 / 8 / 5 | about the same |

## Each repo's own numbers
The ratio is adjusted for commit size. Below 0.95 is "lower", above 1.05 "higher".

| Repo | Stars | Language | AI-labelled reworked | Other reworked | Ratio | Direction |
|---|---|---|---|---|---|---|
| langgenius/dify | 162,960 | Python | 31.3% of 403 | 25.8% of 5,427 | 1.21 | higher |
| electron/electron | 124,338 | C++ | 35.4% of 288 | 19.1% of 884 | 1.74 | higher |
| zed-industries/zed | 96,719 | Rust | 21.2% of 151 | 22.3% of 6,039 | 0.97 | same |
| astral-sh/uv | 93,252 | Rust | 10.2% of 166 | 20.2% of 1,476 | 0.52 | lower |
| storybookjs/storybook | 91,940 | TypeScript | 41.7% of 2,425 | 46.9% of 5,236 | 0.87 | lower |
| abi/screenshot-to-code | 81,776 | Python | 40.9% of 110 | 46.7% of 332 | 0.89 | lower |
| python/cpython | 77,937 | Python | 6.9% of 379 | 12.1% of 3,243 | 0.56 | lower |
| strapi/strapi | 73,627 | TypeScript | 15.1% of 238 | 12.2% of 917 | 1.18 | higher |
| crewAIInc/crewAI | 61,817 | Python | 8.5% of 236 | 27.2% of 701 | 0.53 | lower |
| rails/rails | 59,067 | Ruby | 7.7% of 222 | 8.9% of 1,958 | 0.90 | lower |
| appwrite/appwrite | 58,885 | TypeScript | 40.5% of 3,761 | 41.0% of 10,424 | 0.99 | same |
| CherryHQ/cherry-studio | 54,388 | TypeScript | 25.8% of 1,017 | 24.1% of 3,030 | 1.08 | higher |
| moeru-ai/airi | 52,328 | TypeScript | 29.5% of 146 | 30.0% of 1,916 | 1.02 | same |
| cypress-io/cypress | 51,060 | TypeScript | 11.1% of 631 | 11.2% of 249 | 0.97 | same |
| calcom/cal.diy | 50,791 | TypeScript | 18.0% of 428 | 22.2% of 464 | 0.88 | lower |
| pandas-dev/pandas | 50,759 | Python | 4.4% of 1,523 | 5.1% of 941 | 0.81 | lower |
| exo-explore/exo | 48,799 | Python | 23.6% of 258 | 36.8% of 367 | 0.69 | lower |
| apache/airflow | 47,916 | Python | 13.0% of 246 | 10.4% of 5,769 | 1.26 | higher |
| prisma/orm | 47,823 | TypeScript | 37.2% of 680 | 43.7% of 4,270 | 0.83 | lower |
| cli/cli | 47,599 | Go | 18.8% of 558 | 21.6% of 343 | 0.88 | lower |
| mifi/lossless-cut | 47,023 | TypeScript | 33.3% of 201 | 9.2% of 119 | 3.64 | higher |
| milvus-io/milvus | 46,861 | Go | 11.4% of 746 | 15.1% of 1,483 | 0.77 | lower |
| streamlit/streamlit | 46,745 | Python | 8.8% of 566 | 5.9% of 758 | 1.47 | higher |
| getsentry/sentry | 45,987 | Python | 21.2% of 3,696 | 23.7% of 12,463 | 0.90 | lower |
| ray-project/ray | 44,516 | Python | 8.1% of 799 | 9.2% of 2,404 | 0.90 | lower |
| HeyPuter/puter | 44,372 | TypeScript | 24.8% of 133 | 21.6% of 1,961 | 1.29 | higher |
| gradio-app/gradio | 44,298 | Python | 9.8% of 133 | 19.9% of 452 | 0.76 | lower |
| gitroomhq/postiz-app | 43,690 | TypeScript | 11.4% of 343 | 13.2% of 607 | 0.81 | lower |
| agno-agi/agno | 43,485 | Python | 9.8% of 317 | 11.2% of 909 | 0.94 | lower |
| deepspeedai/DeepSpeed | 43,431 | Python | 5.7% of 106 | 6.4% of 452 | 1.17 | higher |
| chatboxai/chatbox | 42,736 | TypeScript | 21.1% of 228 | 21.1% of 787 | 0.99 | same |
| appsmithorg/appsmith | 41,375 | TypeScript | 2.2% of 184 | 2.5% of 203 | 1.03 | same |
| HKUDS/LightRAG | 41,151 | Python | 24.9% of 1,501 | 38.4% of 1,894 | 0.69 | lower |
| pola-rs/polars | 40,832 | Rust | 9.1% of 154 | 9.5% of 2,011 | 0.99 | same |
| novuhq/novu | 40,508 | TypeScript | 21.6% of 951 | 30.3% of 857 | 0.71 | lower |
| videojs/video.js | 40,311 | TypeScript | 24.9% of 301 | 44.8% of 888 | 0.57 | lower |
| mattermost/mattermost | 39,848 | TypeScript | 7.5% of 816 | 7.4% of 977 | 1.19 | higher |
| sgl-project/sglang | 39,786 | Python | 25.3% of 1,746 | 24.9% of 10,508 | 1.04 | same |
| stanfordnlp/dspy | 39,505 | Python | 8.2% of 134 | 8.3% of 193 | 1.32 | higher |
| RSSNext/Folo | 39,488 | TypeScript | 6.0% of 617 | 12.1% of 264 | 0.46 | lower |
| CopilotKit/CopilotKit | 39,262 | TypeScript | 30.2% of 1,588 | 36.4% of 6,709 | 0.82 | lower |
| dotnet/aspnetcore | 38,566 | C# | 17.7% of 519 | 15.5% of 731 | 1.11 | higher |
| langfuse/langfuse | 38,536 | TypeScript | 25.6% of 2,024 | 32.6% of 2,327 | 0.83 | lower |
| keycloak/keycloak | 38,348 | Java | 6.8% of 132 | 7.8% of 2,322 | 0.86 | lower |
| medusajs/medusa | 37,703 | TypeScript | 21.1% of 109 | 18.6% of 1,114 | 1.34 | higher |
| wailsapp/wails | 37,349 | Go | 15.9% of 107 | 12.1% of 494 | 1.33 | higher |
| pnpm/pnpm | 37,257 | Rust | 37.4% of 763 | 42.5% of 3,311 | 0.89 | lower |
| solidjs/solid | 37,086 | TypeScript | 31.5% of 1,617 | 23.2% of 380 | 1.43 | higher |
| jdx/mise | 37,009 | Rust | 19.8% of 1,782 | 18.5% of 1,962 | 1.07 | higher |
| seaweedfs/seaweedfs | 36,558 | Go | 8.7% of 744 | 13.6% of 2,964 | 0.76 | lower |
| qdrant/qdrant | 36,017 | Rust | 14.9% of 706 | 19.0% of 1,024 | 0.79 | lower |
| microsoft/WSL | 34,615 | C++ | 17.5% of 263 | 21.5% of 674 | 0.81 | lower |
| apache/kafka | 34,473 | Java | 2.0% of 102 | 6.1% of 1,568 | 0.35 | lower |
| nicolargo/glances | 34,105 | Python | 54.7% of 236 | 29.3% of 550 | 1.84 | higher |
| topoteretes/cognee | 33,980 | Python | 26.9% of 1,154 | 31.9% of 3,200 | 0.84 | lower |
| onyx-dot-app/onyx | 33,774 | Python | 21.8% of 1,277 | 21.3% of 3,725 | 1.04 | same |
| emilk/egui | 32,809 | Rust | 7.2% of 138 | 7.0% of 302 | 0.92 | lower |
| openai/openai-python | 32,356 | Python | 38.5% of 122 | 33.0% of 288 | 0.72 | lower |
| AvaloniaUI/Avalonia | 31,927 | C# | 2.9% of 104 | 4.5% of 758 | 0.86 | lower |
| ComposioHQ/composio | 31,574 | TypeScript | 44.2% of 317 | 30.3% of 1,100 | 1.41 | higher |

Repos differ a lot: from 0.35 to 3.64. Rework rates also differ a lot between repos for both groups (from about 2% to over 50%), mostly because some projects keep work-in-progress commits and others squash each pull request into one.

## An outside comparison (added 2026-12-25, not pre-registered)
After publication, Tim Ogilvie of Hokusai wrote that their own measurement across about 500 open-source repos found agents and people reworked at the same rate. Their public per-repo reports ([hokus.ai](https://hokus.ai/leaderboards/rework)) cover 15 of this study's 60 repos, so the two can be set side by side. The methods differ: they count merged pull requests that were "mostly rewritten within 30 days" and treat any detectable agent signal as agent work; this study counts commits where later commits deleted 30% or more of the added lines, and reads AI labels in the commit. Their figures are whole percents read from their pages on 2026-12-25 (pages dated 2026-10-01; zed-industries/zed 2026-12-01). `compare_hokusai.py` holds them and prints everything below.

- **Which repos are reworked a lot: the two agree.** Ranking the 15 repos by overall rework rate gives a rank correlation of 0.89.
- **Agent work against the rest, pooled: the two agree.** Ours: AI-labelled 19.6% of 18,400 commits, other 23.4% of 59,796. Theirs: agent 7.5% of 8,008 pull requests, no signal 8.9% of 21,623 (my sums from their whole percents, not figures they publish). Their rule is stricter, so their rates are lower; in both, agent work is reworked slightly less often.
- **Which way a single repo leans: the two do not agree.** The gap has the same sign in 8 of the 13 repos where theirs is not zero, and the two sets of gaps correlate at 0.03. Most gaps are one or two points and their figures are rounded, so much of this is noise; the periods also differ. Two repos disagree by more: novuhq/novu (ours −8.8 points, theirs +5) and dotnet/aspnetcore (ours +2.3, theirs −4, on 55 agent pull requests).

| Repo | Ours: AI-labelled | Ours: other | Ours: gap | Theirs: agent | Theirs: no signal | Theirs: gap |
|---|---|---|---|---|---|---|
| langgenius/dify | 31.3% | 25.8% | +5.4 | 8% | 7% | +1 |
| zed-industries/zed | 21.2% | 22.3% | −1.1 | 4% | 6% | −2 |
| python/cpython | 6.9% | 12.1% | −5.2 | 3% | 5% | −2 |
| pandas-dev/pandas | 4.4% | 5.1% | −0.7 | 1% | 3% | −2 |
| milvus-io/milvus | 11.4% | 15.1% | −3.7 | 4% | 7% | −3 |
| getsentry/sentry | 21.2% | 23.7% | −2.5 | 8% | 10% | −2 |
| ray-project/ray | 8.1% | 9.2% | −1.1 | 3% | 2% | +1 |
| novuhq/novu | 21.6% | 30.3% | −8.8 | 15% | 10% | +5 |
| mattermost/mattermost | 7.5% | 7.4% | +0.1 | 5% | 5% | 0 |
| sgl-project/sglang | 25.3% | 24.9% | +0.4 | 9% | 10% | −1 |
| CopilotKit/CopilotKit | 30.2% | 36.4% | −6.2 | 17% | 25% | −8 |
| dotnet/aspnetcore | 17.7% | 15.5% | +2.3 | 4% | 8% | −4 |
| langfuse/langfuse | 25.6% | 32.6% | −7.0 | 10% | 11% | −1 |
| jdx/mise | 19.8% | 18.5% | +1.3 | 6% | 6% | 0 |
| onyx-dot-app/onyx | 21.8% | 21.3% | +0.5 | 7% | 8% | −1 |

**Why novuhq/novu disagrees (added 2026-12-25, after the table above).** Matching the pull requests one by one over Hokusai's period (merged April to July 2026) shows two causes, and the direction flips only when both apply. All rates here use this study's 30% rule, on commits whose title carries a pull request number.

| What is counted | Agent / AI-labelled | The rest |
|---|---|---|
| This study's labels, code commits only | 24.8% of 500 | 35.0% of 343 |
| Hokusai's labels, code commits only | 6.6% of 61 | 30.7% of 782 |
| This study's labels, all commits | 28.7% of 645 | 32.7% of 394 |
| Hokusai's labels, all commits | 37.0% of 135 | 29.2% of 904 |

- **Dependency updates.** 81 of the 142 pull requests they mark as agent work are not in this study's code commits, and 70 of those change `pnpm-lock.yaml`. Of those 70, 64% count as reworked, probably because the next update overwrites the same lines.
- **Cursor pull requests opened by a person.** 439 code pull requests carry an AI label here and "No agent signal" there. Of 25 picked at random and looked up on GitHub, all have a Cursor co-author line in the merge commit, 20 come from a `cursor/` branch, and all were opened by a person. Whether Hokusai means to leave these out is not known; they have been asked.

This was checked for novu only, not for the other 14 shared repos. No number of the study changes.

What this adds: a second team with a different unit, rule and detector reaches the same overall answer on shared repos. What it does not add: support for reading one repo's lean as a fact about that project. I have no tie to Hokusai, which sells a rework-prediction product; their method was not audited here.

## If moved code is not counted as deleted (added 2026-12-25, not pre-registered)
The study's rule counts a line as deleted when a later commit removes it from its file, even if that commit moves it to another file (a rename, a split file). That is a flaw in the measure: moved code is not reworked code. It was found after publication. All 60 repos were read again at the same commits, following moved lines to their new file and watching them there. A move means that, in one commit, two files share at least 5 lines of 20 or more characters deleted from one and added to the other. The old rule was run beside the new one and gave the stored value for all 171,021 commits.

| | AI-labelled | Other | Ratio (95% interval) | Repos lower / higher / same |
|---|---|---|---|---|
| As published | 23.7% | 25.2% | 0.93 (0.88 to 0.98) | 33 / 18 / 9 |
| Moved lines followed | 18.6% | 20.4% | 0.91 (0.86 to 0.96) | 35 / 17 / 8 |

- **The statement does not change: "about the same".** Same direction in 35 of 60 repos (58%), still short of the 70% that "reworked less often" needed.
- **The rates were too high.** In both groups, about a fifth of the commits counted as reworked no longer are.
- **Single repos are less stable than the table above suggests.** 13 of 60 change side, and six go from one direction to the other: nicolargo/glances (1.84 to 0.34), HeyPuter/puter (1.29 to 0.46), jdx/mise (1.07 to 0.68), langgenius/dify (1.21 to 0.91), keycloak/keycloak (0.86 to 1.17) and pnpm/pnpm (0.89 to 1.31). electron/electron moves further out (1.74 to 2.51).

Every other number on this page uses the published rule, including the comparison with Hokusai. aimpg follows moved lines from the first release after 0.12.0, so its output on these repos will not match the table above; use 0.12.0 or earlier to reproduce it. Moves of fewer than 5 long lines, and lines rewritten while being moved, still count as deleted. Per repo: [moved_code.csv](moved_code.csv).

## What this does and does not say
- **It says:** in these 60 projects, commits that carry an AI label hold up about as well over 30 days as the commits next to them.
- **It does not say AI-written code is as good as human-written code.** Labels are voluntary. Much AI-assisted work carries no label and sits in the "other" group.
- **It is not an experiment.** People choose when to use a tool and when to label. Labelled commits may differ in task, author and review. Only repo and commit size are adjusted for.
- **"Reworked" is not "wrong".** Deleting lines can be normal iteration.
- **Only merged work is visible.** AI work that review rejected never reaches the default branch.
- **Popular, established open-source projects only.** Nothing here speaks for private codebases.

## Deviations from the pre-registration
- **Who did the hand check:** the pre-registration says the messages "are read"; they were read by Claude, not by a person.
- **One extra check** (without openai/openai-python) was added after the hand check and is marked as not pre-registered.
- **One check of the measure** (moved code) was added on 2026-12-25 and is marked as not pre-registered.
- **One outside comparison** (with Hokusai's reports on 15 shared repos) was added on 2026-12-25 and is marked as not pre-registered. No number of the study changed.
- Nothing else changed. The scripts that produced the numbers are the frozen ones.

## Files
- [report.json](report.json): every number above, as `report.py` wrote it.
- [repos.csv](repos.csv): each included repo's numbers and the commit its history was read at.
- [repos_read.csv](repos_read.csv): all 184 repos read, their counts, and whether they met the inclusion rule.
- [candidates.json](candidates.json): the 2,859 candidates and how many of their latest 100 commits were labelled.
- [data.tar.gz](data.tar.gz): the commit rows of the 60 included repos (commit id, tool named, lines added, shares deleted, flags).
- [handcheck.csv](handcheck.csv): the 200 commits read and the judgment on each.
- [extras.py](extras.py): writes the two tables and the extra check.
- [moved_code.py](moved_code.py), [moved_code.csv](moved_code.csv): the check of moved code added on 2026-12-25, and its result per repo.
- [compare_hokusai.py](compare_hokusai.py): the outside comparison added on 2026-12-25, with the figures read from Hokusai's pages.

To recompute:

```bash
tar xzf docs/study/ai-labels/results/data.tar.gz -C /tmp
```

```bash
uv run python docs/study/ai-labels/report.py /tmp/data
```

## Disclosure
aimpg is built by one developer using Claude Code. The author has no affiliation with any tool vendor and receives nothing from them. Claude is one of the tools whose labels are counted, Claude ran the analysis, and Claude did the hand check.
