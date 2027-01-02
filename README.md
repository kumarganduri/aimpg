# aimpg

**Miles per gallon for AI coding.** Your AI bill tells you what you spent. aimpg tells you what you got for it: what each change cost that shipped and was still there 30 days later.

```bash
uvx aimpg report --demo   # a sample, from made-up data
uvx aimpg report          # yours, from the Claude Code and Codex logs already on your machine
```
```
WORKING CHANGES (commits that shipped and lasted 30 days)
  8 of 9 judged commits are working changes (89%) · 0 reverted · 1 reworked · 0 never shipped
  Cost per working change: $1.44  (AI spend on judged commits ÷ working changes)
  Waste ratio: 23% of that AI spend went into work that didn't last
```
*(From the demo.)* Free, open source, and nothing is uploaded.

## Why

- **A bill shows spending, not results.** You can see the monthly invoice and the commit count. Neither says how much of the AI's work lasted.
- **"The agent said it's done" is not evidence.** Code that is reverted or rewritten a week later was paid for twice.
- **Model choice is usually a guess.** A cheaper model may do the same job on your code, or it may not. You can measure it.

## What it does

| Your question | Command | What it reads |
|---|---|---|
| What did my AI coding cost (money, energy, CO₂), and how much of that work lasted? | `uvx aimpg report` | The Claude Code, Codex or Cursor usage already on your machine |
| What did each file and function cost to write, and what did the code I threw away cost? | `uvx aimpg price` | Your AI usage, and the git history of the repo |
| Did my plan's limit shrink, or did I use more? | `uvx aimpg limits` | The limit percentages Codex logs, and Claude Code's (in a terminal) once `aimpg live` is installed |
| Would a cheaper model or another setup do the same job on my code? | `uvx aimpg replay select .` | Your own past commits, redone in a sandbox and judged by your tests (needs an API key; about $0.10–0.30 a run) |
| Does the AI-labelled work in this repo hold up as well as the rest? | `uvx aimpg repo` | Git history only: no logs, no model |
| Did changing CLAUDE.md or AGENTS.md change how long the AI's work lasts? | `uvx aimpg rules` | Git history only: no logs, no model |
| In which folders is the AI's work redone most, and which commits lost the most? | `uvx aimpg where` | Git history only: no logs, no model |
| How much of this repo's work says AI helped, and did a rule change alter that? | `uvx aimpg credits` | Git history only: no logs, no model |
| What did my year of coding with AI look like? | `uvx aimpg year ~/code` | Git history only: no logs, no model |

Everything runs on your machine. Nothing is uploaded.

`uvx` comes with [uv](https://docs.astral.sh/uv/getting-started/installation/) and runs aimpg without installing it. Without uv: `pipx install aimpg` or `pip install aimpg` (Python 3.10 or newer), then type `aimpg` where this page says `uvx aimpg`.

## What we have measured so far

- **[Report No. 1: what AI coding costs per solved task](https://kumarganduri.github.io/aimpg-scoreboard/report-1/)**: 984 pre-registered reruns of 56 real commits. Haiku 5.5 was about 6× cheaper per solved task than Sonnet 5.5 while solving almost as much, and starting a fresh session for the next task cost 13% more than continuing.
- **[Field study: do AI-labelled commits last?](https://kumarganduri.github.io/aimpg-scoreboard/ai-labels/)** In 60 popular open-source projects, 41,342 commits labelled as AI-written were rewritten 0.93 times as often as the 129,679 other commits: about the same. It does not show that AI-written code is as good as human-written code; labels are voluntary.

- **[What happened when Linux dropped its AI label](https://github.com/kumarganduri/aimpg/tree/main/docs/study/linux-label)** In September 2026, 18% of Linux commits said AI helped. In November, after the label was dropped, 5% did. Of 201 people who had been saying so, 142 did not say it once in the month after. It does not show that they stopped using AI.

**What should Report No. 2 test?** [Suggest a setup or a claim to check](https://github.com/kumarganduri/aimpg/discussions/2).

**New here? [aimpg in 5 minutes](https://kumarganduri.github.io/aimpg-scoreboard/start/)** walks you from install to your first numbers, the live status line, and your team's GitHub Action, with copy buttons for every command.

**Using it as a GitHub Action?** Add `uses: kumarganduri/aimpg@v0.18.0` to a workflow and every pull request shows its AI cost, and every week your team's cost per working change. Copy the workflow from [Team numbers, without a server](https://github.com/kumarganduri/aimpg#6-team-numbers-without-a-server).

```
YOUR AI CODING
  Energy   17.31 kWh – 156.95 kWh
  Money    $1,567 at API list prices (Anthropic's and OpenAI's; a subscription costs less)
  Output   454 commits made with AI help

  A typical kept commit:  20.0 Wh – 179.3 Wh · $1.63

WHAT WOULD HAVE SAVED THE MOST (measured on your logs; upper bounds that overlap)
  56% of your agents' tokens were conversation carried over from before your last commit;
  re-reading that cached context is cheap: in aimpg's Report No. 1, starting a fresh session for the next task cost 13% more, not less.

  1. Use a mid-size model for routine work: up to 17% less energy, $408
     95% of your AI energy ran on the largest models (Opus/Fable class).
     → Try Sonnet for routine fixes; check it's good enough on your own commits with `aimpg replay` (model picker).
```

*(Real output from the author's first 30 days, October 2026. Working changes appear once commits are 30 days old, as in the demo above.)*

## What you can do with it

![aimpg in one minute: why it exists, what it does, and what a study of 60 open-source projects found](https://raw.githubusercontent.com/kumarganduri/aimpg/main/docs/aimpg-explainer.gif)

![aimpg: your receipt, the live status line, and Report No. 1's findings](https://raw.githubusercontent.com/kumarganduri/aimpg/main/docs/aimpg-clip.gif)

### Every day: what needs you?

```bash
aimpg now              # every session on this machine: what it asks, whether it was tested, what is still running
aimpg now 1            # catch up on the first one: what you said, what it did since, what it wants
aimpg now open 1       # go to it
aimpg now next         # or skip the list: go to the next session that needs you, caught up; again for the one after
aimpg now leave        # before you walk away: what will stand still without you
aimpg now away         # you slept, they worked: what every session did while you were gone
aimpg now todo         # the jobs your agents left for you: "press Sync on that page"; todo 1 2 ticks two of them off
aimpg now done 1       # clear it, until something new happens there
aimpg now install      # one notification when an answer, an error or a permission has waited two minutes for you, one when an agent's own background job is not back after 45 minutes, and one more when you return to your Mac (Claude Code; on Linux it needs notify-send)
```

You start a few agents, and then you become their pager: "is it done?", "let me know when it's done". `aimpg now` answers for all your Claude Code and Codex sessions at once: which one asks you something, and what; which one stopped halfway; which finished. It also shows whether the tests ran after the last edit (for Codex in sessions saved in its newer format, which keeps whole commands), and for Claude Code which one is stuck on a permission. Sessions a script started, such as `codex exec` or `claude -p`, are left out. For the ones still working it shows how long that usually takes in that folder. A question stays on the list until you answer or clear it, for up to 30 days: of 510 questions the author's agents asked, 13 waited more than a day, most of them four to six.

`aimpg now 1` saves you scrolling back: your last message and the question it answered, the files changed and how many are not committed, commits and how many are only on your computer, pull requests, the tests, and what it wants now. If it wants a permission, you see everything it would do: the whole command, or the exact text of an edit, and whether it would run outside the sandbox. Test results are read from what the tests printed, because `pytest | tail` reports success even when tests fail: on the author's machine about one test run in five failed that way. Tests that ran in the background count once a later step has read their result.

It gets better with use. Beside a question it shows how you answered others like it, and when you have said yes at least ten times to something harmless, such as committing locally, and never anything else, it offers one sentence for your `CLAUDE.md` that settles it. It never offers that for publishing, merging, deleting or spending. `aimpg now --week` shows how quickly you came back to finished work, and how long agents stood still waiting for a permission: 49 hours in the two weeks to 1 January 2027 for the author, added up over all sessions, or 32 by the clock; one session waited 13 hours in one night. When it was a hook that asked, an extra check you or a tool added to Claude Code, it says so, with the hook's own reason, how often it asked and how often you said yes. When most of the commands that waited have something in common, it says what, with a sentence for your `CLAUDE.md` that asks the agent to work differently and allows nothing new. For the author it was `rm` inside a longer command: in 23 of 42 commands that waited, and in 4% of all commands. Once the sentence is in your `~/.claude/CLAUDE.md`, it compares the week before with the time since, so you can see whether it helped. It does the same for messages that only keep an agent moving: how many were a yes, "keep going" or "is it done?", and how many of those came after an agent stopped without asking anything. `aimpg now away` names the command that held each one up.

It only reads. It never answers for you, keeps counts and times but no text and no folder names, and sends nothing. On the author's own sessions, in a period not used to build it, 81% of what it called a question got a yes or a no, and it caught 88% of all such decisions.

### 0. See it live while you work
```bash
uv tool install aimpg && aimpg live install     # shows the change, asks y/N, keeps a backup
```
```
⚡ task $1.96 · usual $2.05 · ctx 160k (92% from before your last commit) · 5h 63% · week 41%
```
After the agent commits, one line for you only (never sent to the model): *"that commit cost $2.40 over 31 AI requests."* Undo with `aimpg live uninstall`.

### Using Cursor?
Cursor keeps its token counts online. Download them at **cursor.com/dashboard → Usage → Export CSV**, then:
```bash
aimpg report --cursor-usage ~/Downloads/usage-events.csv --cursor-repo ~/code/myproject
```
Team export? Add `--cursor-user "Your Name"` to count only your rows.

### 1. See your AI footprint in terms you can picture
`aimpg report` reads the Claude Code (and Codex CLI) logs already on your machine and ties every AI request to the git commit it produced. Energy is shown as an honest range and translated into kettles, phone charges, EV kilometres and CO₂. Money is the cost at Anthropic's and OpenAI's API list prices; on a subscription you pay less, so read it as the value of the work, not your bill.

`aimpg report --share` also writes a card to post, with totals only (no repo names, commit messages or code), and prints a one-line post to go with it. If you post yours, tag it **#AIcodingMPG**:

![aimpg share card](https://raw.githubusercontent.com/kumarganduri/aimpg/main/docs/receipt-card.png)

### 2. Get tips measured on your own habits, not generic advice
The receipt replays your own logs under "what if" rules and tells you what would have saved the most, in Wh and dollars. For example: how much energy went into re-reading old conversation in long sessions, or into running the biggest model for routine fixes.

### 3. Find the cheapest model that's good enough for your code
```bash
aimpg replay select ~/my-repo                      # free: finds commits your tests can judge
aimpg replay models ~/my-repo --cap 15 --task-mode tests
```
```
model         solved  $ / solved task  energy per solved task
sonnet         10/10            $0.12  0.5–6.3 Wh ≈ <1 full phone charges
opus           10/10            $0.33  2.0–21.9 Wh ≈ <1–1.3 full phone charges
haiku           8/10            $0.38  3.3–28.0 Wh ≈ <1–1.6 full phone charges

Use sonnet: it solved 100% of tasks (best: 100%) at 3.1x lower cost per solved task than haiku.
```
*(Real result on the author's Legwork repo, 10 commits per model, $7.56 total.)* **The cheapest model per token was the most expensive per task:** Haiku needed about 38 requests and 2.5 minutes per task, where Sonnet needed 7 requests and 25 seconds. Sonnet was cheapest on 9 of the 10 commits. In [Report No. 1](https://kumarganduri.github.io/aimpg-scoreboard/report-1/), across 56 commits from other projects, it was the other way round: Haiku was about 6× cheaper per solved task. That is the reason to test on your own code.

It re-does your real past commits with each model in a locked sandbox, and **your own tests decide** what counts as solved.

**Make it the team's default:** `aimpg defaults --repo .` reads that evidence and proposes the repo's default model for Claude Code; `--apply` writes it to `.claude/settings.json` (it asks first and keeps a backup). Commit it, and everyone on the repo starts with the model your own tests showed is good enough; anyone can still switch with `/model`.

### 4. Verify any efficiency claim on your own code
Token savers, prompts, hooks, CLAUDE.md files, models, even other agents: one command reruns your real commits both ways in a locked sandbox, and your own tests judge them.
```bash
aimpg verify --challenger rtk --claim "rtk saves tokens"          # a token saver
aimpg verify --append-prompt "Be terse."                          # your own prompt (or --claude-md / --settings)
aimpg verify --challenger haiku                                   # a cheaper model
aimpg verify --challenger codex:gpt-6.1-sol                       # another agent (needs an OpenAI API key)
aimpg verify --challenger "cmd:aider --yes --message {task}" --hosts api.openai.com --key-env OPENAI_API_KEY
```
It shows the plan and the worst-case cost, and spends nothing until you type `y` (default: 10 commits × 2 repeats, $15 cap). The answer is always to one question: **does the challenger solve as much, for less?**
```
CLAIM: rtk saves tokens
VERDICT: NOT PROVEN
  · energy difference not proven

  setup                     solved      $ per solved   energy per solved task
  claude-code                36/40             $0.17   0.9–11.8 Wh
  claude-code+rtk            32/40             $0.21   1.1–14.2 Wh

  Energy, same tasks: +10% (interval -11%…+35%, 17 shared solved commits)
```
That's the real result on the author's Legwork repo: no reliable energy saving shown on one repo (RTK advertises token savings; a larger, pre-registered study across several public repos is under way). Your repo may differ, and now you can check.

Every run writes a **record** (`~/.aimpg/verify/*.record.json`) holding versions, both setups, each run's tokens, $ and outcome, and the verdict, but never code, diffs or commit messages. Repo and commits are hashed unless you add `--public`. Anyone can recheck the math and the record's consistency for free with `aimpg verify --check record.json` (it can't prove the runs happened), and rerun a public record from the scoreboard on their own machine with `aimpg verify --rerun records/<user>/<id>.json --repo <clone>`, which first shows every command, hook and prompt the record would run and asks before running them. Private records keep only fingerprints (SHA-256) of your prompts, CLAUDE.md, settings and commands, never the text. Records also list every redone attempt and excluded commit.

**Share it:** `aimpg submit <record>` publishes a stripped-down copy on the [public scoreboard](https://kumarganduri.github.io/aimpg-scoreboard) (no code, prompts, commit ids or repo name). It shows the exact file first and asks, then opens a pull request. Results only count once enough repos and people back them, and only independent reruns make the headline.

Same model: the energy test decides (it must hold at every corner of the energy ranges). Different models or agents: cost per solved task decides, because model sizes are secret. A challenger that solves more than 10 points fewer tasks is never "supported". Codex runs are measured from its own logs and priced from OpenAI's published prices. Codex logs in with an OpenAI **API key** (a ChatGPT subscription login can't be used inside the sandbox); the key is written to the run's throwaway folder and deleted when the run ends. Other commands are judged on solve rate and time only.

### 5. Show the cost of each pull request
```bash
aimpg pr --base main            # markdown summary of this branch's AI energy and cost
aimpg pr --base main --post     # add it as a comment on the open PR (uses gh)
```
> ### ⚡ AI energy for this pull request
> **73.4 Wh – 564.0 Wh** ≈ 4–33 full phone charges · 34–258 g CO₂ · **$5.76** API-equivalent

### 6. Team numbers, without a server
Each developer who opts in shares a small note on **their own** commits (cost, energy range, request count; never prompts or code) as git notes that travel with the repo:
```bash
aimpg notes push          # writes notes on your AI-assisted commits and pushes refs/notes/aimpg
```
Then add the GitHub Action to the repo:
```yaml
# .github/workflows/aimpg.yml
on:
  pull_request:
  schedule: [{cron: "0 8 * * 1"}]          # weekly team rollup
permissions: {contents: read, pull-requests: write}
jobs:
  aimpg:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - uses: kumarganduri/aimpg@v0.18.0   # or pin a commit SHA: it runs with your repo token
        with:
          mode: ${{ github.event_name == 'pull_request' && 'pr' || 'rollup' }}
          comment: "true"
```
On pull requests it posts the PR's AI cost ("$4.10 · 0.20–1.90 kWh · 9 model requests"). Weekly, it writes the team's **cost per working change**, waste ratio and trend to the run summary. Working changes are judged from the repo's own history. Team numbers appear only once at least 5 people share notes (`min-group` lowers it if your team agrees), and never per person. Anyone with read access to the repo can read the notes.

### 7. Report for a team or a sustainability report
```bash
aimpg export --csv ai-energy.csv --no-subjects --no-authors
```
One row per AI-assisted commit: date, repo, energy range, CO₂ range and cost. Teams can combine everyone's files. The privacy switches drop commit messages and author emails.

For a standard figure, `aimpg sci --json sci.json` reports your carbon intensity in the Green Software Foundation's [SCI for AI](https://github.com/Green-Software-Foundation/sci-ai/blob/main/SPEC.md) format (Consumer SCI). It uses the spec's units: per million tokens, per AI-assisted commit (a "workflow execution" for agentic AI), and per working change. The JSON lists the boundary, every input with its source, and what's left out. Embodied hardware emissions come from Google's measured per-prompt figures; grid intensity is location-based, because the spec doesn't let offsets or renewable certificates lower the score.
```
  per million tokens         2.18–21 g CO₂e
  per AI-assisted commit     19.3–185 g CO₂e
  per working change         once commits are 30 days old
```

### 8. See whether AI-labelled commits last in any repo (no logs needed)
```bash
uvx aimpg repo
```
Run it inside any git repo, or give a path. It finds the commits that carry an AI tool's label (a `Co-Authored-By: Claude` or `Assisted-by:` line, Claude Code's "Generated with" line, or an agent such as Copilot as the author) and compares them with the other commits of the same repo: how often later commits deleted 30% or more of the lines within 30 days, by size of commit, and how often a commit was reverted outright. Lines that a later commit moves to another file are followed there, not counted as deleted. Nothing is uploaded and no model is called; it reads git history only.

Add `--share` for a card image of the result and a one-line post to go with it (counts and rates only; `--no-name` leaves the repo's name off).

This is the comparison from the [field study of 60 popular open-source projects](docs/study/ai-labels/results/RESULTS.md) (AI-labelled commits were reworked 0.93 times as often as the rest: about the same; 0.91 when moved code is followed, as this command does), on your repo. One repo is a small sample, labels undercount AI use, and "reworked" is not "wrong"; the output says so.

### 9. See what happened when your instructions file changed (no logs needed)
```bash
uvx aimpg rules
```
Repos keep standing instructions for coding agents in files such as `CLAUDE.md`, `AGENTS.md` or `.cursorrules`. `aimpg rules` reads when those files changed, cuts the repo's history into periods at the biggest changes, and shows for each period how many AI-labelled commits were reworked within 30 days. The other commits are shown beside them: when both groups move together, the cause is the project, not the file.

It is a before/after comparison on one repo, not an experiment. It can show that something changed after you rewrote your instructions, not that the rewrite caused it. Periods with few commits swing a lot by chance, so a change only starts a period when at least 20 AI-labelled commits sit on each side of it.

### 10. See where the AI's work is redone (no logs needed)
```bash
uvx aimpg where
```
`aimpg repo` gives one rate for the whole repo. `aimpg where` splits it by folder and marks the folders where AI-labelled commits are reworked far more often than in the rest of the repo, unless the other commits there are reworked just as often (then the folder is busy for everyone). It also lists the AI-labelled commits that lost the most lines within 30 days, each with the commit that did most of the deleting, so you can read why instead of guessing.

```text
  BY FOLDER  (most reworked first; folders with at least 10 AI-labelled commits)
    Folder          AI-labelled, reworked   Other, reworked
    api/            60.0% (12 of 20)        10.0% (1 of 10)         ◀ stands out
    core/           6.7% (2 of 30)          —

  ONE COMMIT DID 68% OF THE DELETING
    035166c9  remove the v1 engine
    It deleted 3,476 lines from 27 AI-labelled commits. That is usually a rewrite or a removed feature,
    not 27 separate mistakes. Setting it aside, AI-labelled commits were reworked 12.6% (11 of 87).
```

When one commit did a quarter or more of all the deleting, it is named and the repo's rate is shown with it set aside: a rewrite is not the same thing as work that keeps getting redone. A folder that stands out is where missing context is costing the most, and a folder-level `CLAUDE.md` or `AGENTS.md` is the cheap thing to try; `aimpg rules` then shows whether anything moved. Lines moved to another file are followed there and not counted as deleted. A folder with a few dozen commits is a small sample; the output says so.

### 11. Your year of coding with AI (no logs needed)
```bash
uvx aimpg year ~/code --share
```
Give it a repo, or the folder your projects are in. It finds the commits you made this year and shows how many carry an AI tool's label month by month, how much of the code you added is still there, how often it was reworked, your longest streak and busiest day. `--share` writes a card with counts only: no repo names, commit messages, people or costs.

This is part of what it prints for one open-source project, langfuse, with `--everyone` (1 January to 25 December 2026):

```text
  WITH AI   53% of the code commits carry an AI tool's label (3,145 of 5,989)
            Claude 1,715, Cursor 1,409, Codex 15, Copilot 6

    Jan  ░░░░░                            157   9% AI
    Apr  █░░░░░                           192   24% AI
    Jul  ████████░░░░░░░░░                574   49% AI
    Oct  ██████████████░░░░░░░░░          782   60% AI
    Dec  █████████████████████░░░░░░░░░ 1,035   69% AI

  STILL STANDING   74% of the code lines added this year are still there (1,239,588 of 1,675,416)
```

"Still there" follows lines that were moved to another file. Late work has had less time to be deleted, so the figure flatters it. Commits are matched to you by the name and email git is set up with; add others with `--author`, or count the whole team with `--everyone`. In January it shows the year that just ended; `--year 2025` picks any year.

### 12. See who says AI helped, and what a rule change did (no logs needed)
```bash
uvx aimpg credits
uvx aimpg credits --changed 2026-10-09      # the day your AI policy, or a tool's default setting, changed
```
It shows month by month what share of commits credit an AI tool. With `--changed` it follows the same people: those who credited AI in the 30 days before and kept committing. Some people always drop out, so it runs the same test at earlier dates to show what an ordinary month looks like in your repo.

Linux is the clearest case so far. The kernel dropped its `Assisted-by` line in October 2026 (it still asks people to describe tool use in the cover email):

```text
  THE SAME PEOPLE, before and after 2026-10-09 to 2026-10-21
  196 credited AI in the 30 days before and kept committing.
    credited AI in none of their later commits   156 of 196 (80%)
    share of their commits crediting AI          51% before, 8% after
  An ordinary month here (8 earlier dates, same test):
    credited AI in none of their later commits   30% to 49%
    change in share crediting AI                 -5 to +14 points  (this time -44 points)
```

A credit is a line somebody, or their tool, wrote: fewer credits does not mean less AI. The report shows counts only and never names a person; `--share` writes a card with the totals, without the repo's name. [How this was measured](docs/study/linux-label/README.md).

### 13. See what 1% of your plan's limit buys
```bash
aimpg limits
```
```
  CODEX, weekly limit  (codex, plus plan)
    02 Dec to 08 Dec     $4.10  ████████████████████  $3.98 to $4.22, from 34 points and 512 calls
    16 Dec to 22 Dec     $2.02  ██████████            $1.98 to $2.06, from 48 points and 495 calls

    1% of the limit went with 51% less work on this machine than in 02 Dec to 08 Dec, on similar work.
    Either you also used the plan somewhere else (another computer, a chat app), or 1% buys less than it did.
    If this machine was the only place you used it, the second is the likelier one.
```
*(Illustration, not real data.)* A subscription shows a percentage but not what a percent is worth, so "my plan got smaller" and "I used more" look the same. This divides the work done on your machine, at API list prices, by how far the limit moved. It compares only windows with similar work (models, and how much was read from cache) and stays quiet about differences under a third, because a little use elsewhere can cause those.

Codex logs a reading with every call, so past weeks work at once. Claude Code shows its percentages only to the status line, so they are saved from the day you run `aimpg live install`, and only while you use it in a terminal: the desktop app runs aimpg's commit note but, as far as we can see, no status line. `--evidence` writes a table to paste into a bug report, with no prompts, paths or repo names.

**It can't see use elsewhere.** Another computer, or a chat app that shares the limit, makes 1% look as if it bought less. A rise during a break is left out for that reason, but use at the same time can't be told apart. So it never says a provider cut your plan.

### 14. See what your code cost
```bash
aimpg price                      # the whole repo
aimpg price src/checkout.py      # one file, function by function
```
```
  156 commits with a recorded cost since 2026-10-01: $681.21
    still in the code      $614.97    90%
    thrown away             $65.71    10%

  MOST EXPENSIVE FILES
          Cost   Per line   Lines  File
        $20.88     $0.037     583  aimpg/replay/run.py
        $15.08     $0.096     157  aimpg/coach.py
```
*(aimpg's own repo, shortened.)* It works on code you already have: aimpg knows what each AI-assisted commit cost, and follows that commit's lines to where they are today, through squashes, rebases, renames and moves. `--share` writes a card with totals only, with no repo, file or function names.

**A price is a share, not a measurement.** A commit's cost is spread evenly over the lines it added, because nobody can say which line took the most work. Costs are at API list prices. Only commits whose logs aimpg has seen can be priced, and Claude Code deletes its logs after 30 days, so run this or `aimpg report` now and then. Thrown away isn't the same as wasted: a first version that taught you something was worth paying for.

## Privacy

`report`, `pr` and `export` run entirely on your machine with no network calls (except `--fetch` for `git fetch`, and `pr --post`, which talks to GitHub). Your code and prompts are never uploaded. Replays send only the agent's own work to the model API, from a sandbox that can't read your home folder.

## How it works

**Matching requests to commits:** when the agent runs `git commit`, the commit lands inside that tool call, so the match is exact. Within a session, requests since the previous commit belong to the next one. Work before a 2h+ break is shown separately as *lead-up*. Hand-made commits are matched only if you authored them and they touch files the session edited. On the author's history, a hand-labeled check matched 20/20 commits correctly (`evals/`).

**Working changes:** aimpg keeps a small history of what each commit cost (never prompts or code), because Claude Code deletes its own logs after 30 days. Once a commit is 30 days old, it is judged: still on the main branch and not reverted or largely rewritten counts as a *working change*. The receipt then shows **cost per working change** and a **waste ratio** (AI spend on work that didn't last).

**How often "finished" was true:** after each commit the agent makes, aimpg reads what its closing message says about the work, by its wording: finished, an open problem named, or neither. Once the commit is 30 days old, the receipt shows how many of the commits the agent called finished didn't last. Only that class is kept in the history, never the message. It is a rough reading of English wording, so treat it as a trend across many commits; [the FAQ](https://github.com/kumarganduri/aimpg/blob/main/docs/FAQ.md) says how rough. Try it on sample data with `aimpg report --demo`.

### How energy is estimated

**Energy:** an estimate with stated assumption ranges, not a measurement: a physical formula, not a price proxy. Prefill compute for new input, one KV-cache re-read per output token (so long contexts cost more), plus datacenter overhead. Model sizes aren't public, so every number is a range. Overheads follow Google's full-stack measurement of a median Gemini prompt (chips, host CPU and memory, idle capacity, cooling ≈ 1.7× the chips alone), and a chat-sized prompt on a mid-size model comes out at 0.017–0.34 Wh, bracketing Google's disclosed 0.24 Wh ([arXiv 2508.15734](https://arxiv.org/pdf/2508.15734)). Sources for every factor are in [`aimpg/factors.json`](https://github.com/kumarganduri/aimpg/blob/main/aimpg/factors.json), [`aimpg/prices.json`](https://github.com/kumarganduri/aimpg/blob/main/aimpg/prices.json) and [`aimpg/equivalences.json`](https://github.com/kumarganduri/aimpg/blob/main/aimpg/equivalences.json).

**Replays:** each run starts from the code just before your commit, in a fresh, history-free copy, inside a sandbox (Seatbelt on macOS, bubblewrap on Linux). The only network allowed is the model API, through an allowlisting proxy. Your own tests judge the result, and edited tests are always restored before judging. Every token count is cross-checked against Claude Code's own totals. Details are in [docs/designs/aimpg-design.md](https://github.com/kumarganduri/aimpg/blob/main/docs/designs/aimpg-design.md).

Questions people ask (is it sponsored, are the energy numbers guesses, is it safe to run): see the [FAQ](https://github.com/kumarganduri/aimpg/blob/main/docs/FAQ.md).

## Limits (honest list)

- Claude Code and Codex CLI logs are read automatically. Cursor keeps token usage on its servers, so it needs its usage export (see "Using Cursor?" above), and that export doesn't say which folder the work was in: give `--cursor-repo` and requests are matched to your next own commit there by time alone (shown as "by time only"). Replays and `verify` need macOS or Linux and an API key (about $0.10–0.30 per run). On Linux install bubblewrap (`sudo apt install bubblewrap`); Ubuntu 24.04+ also needs a one-time AppArmor rule for bwrap, which aimpg prints if it's missing.
- Windows: `report`, `live` and the team commands are untested there; replays and `verify` need macOS or Linux.
- Replays let code in the sandbox use localhost, because tests start local servers. On macOS that includes services already listening on your machine's localhost (a local database, for example). On Linux each run gets its own private localhost. The internet stays blocked except the model's API.
- Energy is an estimate with a wide range (model sizes are guesses within stated bounds); dollars are close (within about 7% of Claude Code's own session totals on the author's logs).
- Tips are upper bounds and overlap; they can't be added together.
- Replays from commit messages alone are hard (12% solved on the author's repo), so by default (`--task-mode hint`) the agent also gets the names the hidden tests import; `--task-mode tests` shows it the tests themselves, which makes tasks easier than real work but keeps comparisons fair.

## License

MIT
