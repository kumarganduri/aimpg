"""AI-labelled commits in any git history: which commits name an AI coding tool, and did they last?

No logs are needed. A commit is AI-labelled when its message or its author names an AI coding tool:
a `Co-Authored-By: Claude` or `Assisted-by: Claude` line, Claude Code's "Generated with" line, Copilot's
coding agent as the author, and so on. Labels undercount AI use (many people don't add them), so everything here is
about *labelled* commits; unlabelled AI work sits in the "other" group.

    reworked   later commits on the same branch deleted a share of the meaningful lines the commit
               added, within a number of days (aimpg's working-change rule uses 30% in 30 days)
    reverted   a later commit says "This reverts commit <sha>"
"""

from __future__ import annotations

import bisect
import re
import subprocess
from dataclasses import asdict, dataclass

from aimpg import durable, gitkept
from aimpg.gone import Moves, deletions

DAY = 86400
TOOLS = ("claude", "copilot", "cursor", "codex", "gemini", "devin", "aider", "openhands", "jules", "windsurf", "cline", "opencode", "amp",
         "capy", "antigravity", "warp", "junie", "droid", "other AI")
_NAMES = r"claude|copilot|cursor(?: ?agent)?|codex|gemini|devin|aider|openhands|jules|windsurf|cline|opencode|amp"
# A co-author, "assisted by" or "generated with" line that names a tool, or a co-author line with a tool's own address.
# The address must be the one the tool signs with: "someone@openai.com" or "openai-sdks[bot]" is a person or a
# release bot, not Codex. (The field study in docs/study/ai-labels ran with a looser rule, at commit 9b2955b; its
# write-up reports what that rule got wrong.)
_LABEL = re.compile(
    rf"^[ \t]*(?:co-authored-by|co-authored-by-agent|assisted-by):[^\n<]*?\b({_NAMES})\b"
    r"|^[ \t]*(?:🤖 )?generated with \[?(claude) code"
    r"|^[ \t]*co-authored-by:[^\n]*<(?:noreply@(anthropic)\.com|cursoragent@(cursor)\.com|(?:codex|noreply)@(openai)\.com"
    r"|amp@(ampcode)\.com|aider@(aider)\.chat|(openhands)@all-hands\.dev|(?:\d+\+)?(devin)-ai-integration\[bot\]@users\.noreply\.github\.com)>",
    re.I | re.M)
# Credits the rule above cannot read: the session link Claude Code adds, Capy's bot as a co-author, tool names joined to
# another word ("GitHub_Copilot:gpt-5"), and an "assisted by" line that names a model or just says "LLM", as Linux asked for.
# The value must start with the model's name, so "Assisted-by: Bob" and "Assisted-by: smatch" stay out, and so does a person called Ai.
_SESSION = re.compile(r"^[ \t]*claude-session:[ \t]*https://claude\.ai/code/", re.I | re.M)
_CAPY = re.compile(r"^[ \t]*co-authored-by:[^\n]*\bcapy-ai\[bot\]", re.I | re.M)
_ASSISTED = re.compile(r"^[ \t]*(?:ai-)?assisted-by:[ \t]*(?:(github[ _-]?copilot)|(antigravity)|((?:an? )?(?:llm\b|ai\b(?![^\n]*@))|(?:openai[:/ ])?(?:chat)?gpt"
                       r"|(?:deepseek|qwen|glm|kimi|grok|llama\.cpp|mistral)(?=[-:/ .\d\n]|$)))", re.I | re.M)
# Agents that sign as a co-author with their own address or bot account. People are called Junie and Warp too, so the address decides.
_AGENTS = re.compile(r"^[ \t]*co-authored-by:[^\n<]*(?:<(?:(?:oz-)?agent@(warp)\.dev|(junie)@(?:jetbrains\.com|air\.dev)"
                     r"|(?:\d+\+)?(?:(warp)-(?:agent(?:-staging)?|for-oss)|factory-(droid))\[bot\]@users\.noreply\.github\.com"
                     r"|(github@multica\.ai|open-swe@users\.noreply\.github\.com|[^>\n]*(?:sisyphus-dev-ai|sisyphuslabs|oh-my-opencode)[^>\n]*))>)",
                     re.I | re.M)
# "Generated-by: Claude Code (Opus 5.5)", as Apache projects ask for, and its relatives. The value may be free text, so it must
# name a tool or a model. An address after the name means a person ("Assisted by: Devin Smith <d@x.io>") unless it is a no-reply one.
_WRITTEN = re.compile(r"^[ \t]*(?:generated[- ]by|ai-assisted[- ]by|ai-assisted|assisted[- ]by|assisted[- ]with|authored[- ]with)[ \t]*:[ \t]*(\S[^\n]*)",
                      re.I | re.M)
_TOOL_NAME = re.compile(rf"\b({_NAMES}|antigravity|junie)\b", re.I)
_MODEL_NAME = re.compile(r"(?:^|[\s:/`(])(?:(?:chat)?gpt|deepseek|qwen|glm|kimi|grok|mistral|llama\.cpp)(?=[-:/ .)`\d]|$)|^(?:an? )?(?:llm|ai)\b", re.I)
_PERSON = re.compile(r"<(?!noreply@)[^>\s]+@[^>]+>", re.I)
_ADDRESS_TOOL = {"anthropic": "claude", "openai": "codex", "ampcode": "amp"}
# The tool is the commit's author (an agent that commits under its own name)
_AGENT_AUTHOR = re.compile(r"copilot-swe-agent|\bcopilot\[bot\]|devin-ai-integration|claude\[bot\]|claude-code\[bot\]|cursor\[bot\]|cursoragent"
                           r"|google-labs-jules|openhands|codex\[bot\]|chatgpt-codex-connector|aider \(", re.I)
_AGENT_TOOL = (("copilot", "copilot"), ("devin", "devin"), ("claude", "claude"), ("cursor", "cursor"), ("jules", "jules"),
               ("openhands", "openhands"), ("codex", "codex"), ("aider", "aider"))
# Bots that are not coding agents: left out of both groups
_OTHER_BOT = re.compile(r"\[bot\]|dependabot|renovate|github-actions|pre-commit-ci|greenkeeper|snyk-bot|mergify|allcontributors|"
                        r"semantic-release|release-please|weblate|crowdin|imgbot|codecov", re.I)
# Files that are not code: a commit that adds meaningful lines only to these is not a code commit
NOT_CODE = re.compile(r"\.(md|mdx|rst|txt|adoc|lock|json|ya?ml|toml|svg|png|jpe?g|gif|snap|csv|po|pot)$"
                      r"|(^|/)(docs?|\.github|changelogs?|licen[sc]e)(/|$|\.)", re.I)
_FIX = re.compile(r"\s*(?:\w+\()?\s*(fix|bug|hotfix|revert|patch)", re.I)
_PR_NUMBER = re.compile(r"\(#\d+\)\s*$")


def ai_tool(message: str, author: str = "", email: str = "") -> str | None:
    """The AI coding tool a commit names in its message or as its author, or None."""
    who = f"{author} {email}"
    if _AGENT_AUTHOR.search(who):
        return next(tool for key, tool in _AGENT_TOOL if key in who.lower())
    m = _LABEL.search(message or "")
    if not m:
        return _less_common(message or "")
    found = next(g for g in m.groups() if g).lower()
    found = _ADDRESS_TOOL.get(found, found)
    return "cursor" if found.startswith("cursor") else found


def _less_common(message: str) -> str | None:
    if _SESSION.search(message):
        return "claude"
    if _CAPY.search(message):
        return "capy"
    if m := _AGENTS.search(message):
        return next((g.lower() for g in m.groups()[:4] if g), "other AI")
    if m := _ASSISTED.search(message):
        return "copilot" if m[1] else "antigravity" if m[2] else "other AI"
    return next((tool for m in _WRITTEN.finditer(message) if (tool := _written_by(m[1]))), None)


def _written_by(value: str) -> str | None:
    if _PERSON.search(value):
        return None
    if m := _TOOL_NAME.search(value):
        return "cursor" if m[1].lower().startswith("cursor") else m[1].lower()
    return "other AI" if _MODEL_NAME.search(value) else None


def is_other_bot(author: str, email: str) -> bool:
    return bool(_OTHER_BOT.search(f"{author} {email}"))


@dataclass
class Row:
    sha: str
    ts: float
    tool: str | None  # None: no AI label
    added: int  # meaningful lines added
    code: bool  # adds meaningful lines to at least one code file
    gone14: float  # share of its added lines deleted by later commits within 14 days
    gone30: float  # ... within 30 days
    fixed: bool  # some of that deleting (30 days) was done by a commit whose subject starts with fix/bug/revert
    reverted: bool
    fix: bool  # its own subject starts with fix/bug/revert

    @property
    def ai(self) -> bool:
        return self.tool is not None


def messages(repo: str, since: float, ref: str = "HEAD") -> dict[str, tuple[str, str, str]]:
    """sha -> (author name, author email, full message) for the non-merge commits of `ref`."""
    out = subprocess.run(["git", "-C", repo, "log", ref, "--no-merges", f"--since={int(since)}", "--format=%H%x1f%an%x1f%ae%x1f%B%x1e"],
                         capture_output=True, text=True, errors="replace").stdout
    got = {}
    for rec in out.split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) == 4:
            got[parts[0]] = (parts[1], parts[2], parts[3])
    return got


def _gone(commit, later, windows: tuple[float, ...], moves: Moves | None = None) -> tuple[list[float], bool]:
    """Share of the commit's meaningful added lines that later commits deleted within each window
    (seconds, ascending), and whether a fix-titled commit did some of the deleting in the longest."""
    added = {p: lines for p, lines in commit.added.items() if lines}
    total = sum(len(v) for v in added.values())
    gone = [0 for _ in windows]
    fixed = False
    for c, _, _ in deletions(added, commit.ts, later, windows[-1], moves):
        fixed = fixed or bool(_FIX.match(c.subject))
        for i, w in enumerate(windows):
            gone[i] += c.ts - commit.ts <= w
    return [g / total if total else 0.0 for g in gone], fixed


def analyze(repo: str, since: float, now: float, ref: str = "HEAD") -> dict:
    """One row per non-merge commit of `ref` made between `since` and 30 days before `now` that
    adds at least one meaningful line. Dependency and CI bots are left out."""
    msgs = messages(repo, since, ref)
    commits = sorted((c for c in gitkept.load_commits(repo, since, refs=[ref], reflog=False) if c.sha in msgs), key=lambda c: c.ts)
    times = [c.ts for c in commits]
    reverts = durable.reverted_shas(repo, since)
    rows, skipped_bots, moves = [], 0, Moves()
    for i, c in enumerate(commits):
        if c.ts > now - 30 * DAY:
            continue  # too new to judge
        name, email, body = msgs[c.sha]
        tool = ai_tool(body, name, email)
        if tool is None and is_other_bot(name, email):
            skipped_bots += 1
            continue
        added = sum(len(v) for v in c.added.values())
        if added == 0:
            continue
        later = commits[i + 1:bisect.bisect_right(times, c.ts + 30 * DAY)]
        (g14, g30), fixed = _gone(c, later, (14 * DAY, 30 * DAY), moves)
        rows.append(Row(c.sha, c.ts, tool, added, any(v and not NOT_CODE.search(p) for p, v in c.added.items()),
                        round(g14, 4), round(g30, 4), fixed, c.sha in reverts, bool(_FIX.match(c.subject))))
    subjects = [c.subject for c in commits]
    return {"rows": [asdict(r) for r in rows], "commits_read": len(commits), "bots_left_out": skipped_bots,
            "squash_share": round(sum(1 for s in subjects if _PR_NUMBER.search(s)) / len(subjects), 3) if subjects else None}


# ---------------------------------------------------------------- comparing the two groups across repos

SIZE_BANDS = (("1 to 20 added lines", 1, 20), ("21 to 100", 21, 100), ("more than 100", 101, 10**9))


def size_band(added: int) -> str:
    return next(label for label, lo, hi in SIZE_BANDS if lo <= added <= hi)


def reworked(row: dict, share: float = durable.REWORK_SHARE, days: int = 30) -> bool:
    return row["gone30" if days == 30 else "gone14"] >= share


def _parts(rows: list[dict], outcome, strata) -> tuple[float, float]:
    """One repo's share of the Mantel-Haenszel sums: (labelled side, other side)."""
    cells: dict = {}
    for row in rows:
        cell = cells.setdefault(strata(row), [0, 0, 0, 0])
        hit = bool(outcome(row))
        if row["tool"] is not None:
            cell[0] += hit
            cell[1] += 1
        else:
            cell[2] += hit
            cell[3] += 1
    num = den = 0.0
    for a, n1, c, n0 in cells.values():
        if n1 and n0:
            num += a * n0 / (n1 + n0)
            den += c * n1 / (n1 + n0)
    return num, den


def by_size(row: dict) -> str:
    return size_band(row["added"])


def risk_ratio(by_repo: dict[str, list[dict]], outcome=reworked, strata=by_size) -> float | None:
    """How many times as often the outcome happened to AI-labelled commits as to the others, comparing
    like with like: a Mantel-Haenszel risk ratio over strata, which are always within one repo (by
    default a repo's commits of one size band). Strata with only one group add nothing. None when
    the others never had the outcome."""
    parts = [_parts(rows, outcome, strata) for rows in by_repo.values()]
    den = sum(d for _, d in parts)
    return sum(n for n, _ in parts) / den if den else None


def interval(by_repo: dict[str, list[dict]], outcome=reworked, strata=by_size, *, resamples: int = 4000, seed: int = 0) -> tuple[float, float] | None:
    """95% interval for risk_ratio from resampling whole repos (commits of one repo move together)."""
    import random

    rng = random.Random(seed)
    parts = [_parts(by_repo[name], outcome, strata) for name in sorted(by_repo)]
    got = []
    for _ in range(resamples if parts else 0):
        sample = [parts[rng.randrange(len(parts))] for _ in parts]
        den = sum(d for _, d in sample)
        if den:
            got.append(sum(n for n, _ in sample) / den)
    if len(got) < 100:
        return None
    got.sort()
    return got[int(0.025 * (len(got) - 1))], got[int(0.975 * (len(got) - 1))]


def directions(by_repo: dict[str, list[dict]], outcome=reworked) -> tuple[int, int, int]:
    """(repos where AI-labelled commits had the outcome less often, more often, about as often),
    each repo adjusted for commit size. "About as often" is a ratio between 0.95 and 1.05."""
    lower = higher = same = 0
    for repo, rows in by_repo.items():
        r = risk_ratio({repo: rows}, outcome)
        if r is None:
            same += 1
        elif r < 0.95:
            lower += 1
        elif r > 1.05:
            higher += 1
        else:
            same += 1
    return lower, higher, same


# The statement rule, fixed before the confirmatory repos were analyzed (docs/study/ai-labels)
EQUIVALENT = (0.80, 1.25)
SAME_DIRECTION = 0.70


def verdict(ratio: float | None, ci: tuple[float, float] | None, lower: int, higher: int, same: int) -> str:
    repos = lower + higher + same
    if ratio is None or ci is None or not repos:
        return "not shown"
    if ci[1] < 1 and lower / repos >= SAME_DIRECTION:
        return "reworked less often"
    if ci[0] > 1 and higher / repos >= SAME_DIRECTION:
        return "reworked more often"
    if EQUIVALENT[0] <= ci[0] and ci[1] <= EQUIVALENT[1]:
        return "about the same"
    return "not shown"
