"""AI-labelled commits read from git history alone."""

import pytest
from gitrepo import Repo, days_ago

from aimpg import labels

LINES = "".join(f"value_number_{i} = compute_something({i})\n" for i in range(10))


@pytest.mark.parametrize("message, author, email, tool", [
    ("feat: x\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>", "Ann", "a@x.io", "claude"),
    ("feat: x\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)", "Ann", "a@x.io", "claude"),
    ("fix: y\n\nco-authored-by: Copilot <175728472+Copilot@users.noreply.github.com>", "Ann", "a@x.io", "copilot"),
    ("fix: y\n\nCo-authored-by: Cursor Agent <cursoragent@cursor.com>", "Ann", "a@x.io", "cursor"),
    ("fix: y\n\nCo-authored-by: someone <noreply@anthropic.com>", "Ann", "a@x.io", "claude"),  # the tool's address
    ("fix: y\n\nCo-authored-by: Codex <codex@openai.com>", "Ann", "a@x.io", "codex"),
    ("fix: y\n\nCo-authored-by: Amp <amp@ampcode.com>", "Ann", "a@x.io", "amp"),
    ("Initial plan", "copilot-swe-agent[bot]", "198982749+Copilot@users.noreply.github.com", "copilot"),  # the agent is the author
    ("fix: z", "devin-ai-integration[bot]", "158243242+devin-ai-integration[bot]@users.noreply.github.com", "devin"),
    ("fix: z", "openhands", "openhands@all-hands.dev", "openhands"),
    ("fix: y\n\nAssisted-by: Claude Sonnet 5", "Ann", "a@x.io", "claude"),  # other wordings people use
    ("fix: y\n\nAssisted-By: Claude Opus 5.5, Claude Code", "Ann", "a@x.io", "claude"),
    ("fix: y\n\nCo-authored-by-agent: Codex", "Ann", "a@x.io", "codex"),
    ("fix: y\n\nCo-authored-by: Devin AI <158243242+devin-ai-integration[bot]@users.noreply.github.com>", "Ann", "a@x.io", "devin"),
    ("fix: y\n\nCo-authored-by: someone <aider@aider.chat>", "Ann", "a@x.io", "aider"),  # the address Aider writes; and the first tool named wins, not the model after it
    ("fix: y\n\nCo-authored-by: aider (gemini/gemini-3.5-flash-lite) <aider@aider.chat>", "Ann", "a@x.io", "aider"),
    # an address that merely contains a vendor's name is a person or a release bot, not the tool
    ("release: 3.35.0\n\nCo-authored-by: openai-sdks[bot] <284451331+openai-sdks[bot]@users.noreply.github.com>", "openai-sdks[bot]", "284451331+openai-sdks[bot]@users.noreply.github.com", None),
    ("fix: y\n\nCo-authored-by: Jane Doe <jane@openai.com>", "Ann", "a@x.io", None),
    ("fix: y\n\nCo-authored-by: Jane Doe <jane@anthropic.com>", "Ann", "a@x.io", None),
    ("fix: y\n\nCo-authored-by: Bob <bob@cursorless.dev>", "Ann", "a@x.io", None),
    ("fix: y\n\nCo-authored-by: Bob <devinb@example.com>", "Ann", "a@x.io", None),
    ("fix: y\n\nAssisted-by: Bob <bob@example.com>", "Ann", "a@x.io", None),
    ("feat: x\n\nCo-authored-by: Claude Monet <monet@example.com>", "Ann", "a@x.io", "claude"),  # a name alone counts: known limit
    ("feat: add Claude and Copilot support to the settings page", "Ann", "a@x.io", None),  # naming a tool is not a label
    ("docs: how to use cursor\n\nCo-authored-by: Bob <bob@example.com>", "Ann", "a@x.io", None),
    ("chore: bump deps", "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com", None),
    ("", "Ann", "a@x.io", None),
    # less common credits, each seen in real projects in 2026
    ("fix: y\n\nClaude-Session: https://claude.ai/code/session_01Rei", "Ann", "a@x.io", "claude"),
    ("fix: y\n\nCo-authored-by: capy-ai[bot] <230910855+capy-ai[bot]@users.noreply.github.com>", "Ann", "a@x.io", "capy"),
    ("fix: y\n\nAssisted-by: LLM", "Ann", "a@x.io", "other AI"),  # the wording Linux asked for in August 2026
    ("fix: y\n\nAssisted-by: LLM coccinelle\nSigned-off-by: Ann <a@x.io>", "Ann", "a@x.io", "other AI"),
    ("fix: y\n\nAssisted-by: gpt 5", "Ann", "a@x.io", "other AI"),
    ("fix: y\n\nAssisted-by: OpenAI:GPT-5.6", "Ann", "a@x.io", "other AI"),
    ("fix: y\n\nAssisted-by: GitHub_Copilot:gpt-5.6", "Ann", "a@x.io", "copilot"),
    ("fix: y\n\nAssisted-by: Antigravity:gemini-3.5-pro", "Ann", "a@x.io", "gemini"),  # the model is named: unchanged
    ("fix: y\n\nAssisted-by: Antigravity", "Ann", "a@x.io", "antigravity"),
    ("fix: y\n\nAssisted-by: smatch:2.0 [static analysis]", "Ann", "a@x.io", None),  # a tool, but not an AI one
    ("fix: y\n\nAssisted-by: Aiden Smith <aiden@example.com>", "Ann", "a@x.io", None),
    ("fix: y\n\nAssisted-by: Glmer <g@example.com>", "Ann", "a@x.io", None),
    ("fix: y\n\nAssisted-by: Ai Nguyen <ai@example.com>", "Ann", "a@x.io", None),  # a person called Ai
    ("fix: y\n\nAssisted-by: AI", "Ann", "a@x.io", "other AI"),
    ("docs: explain the Claude-Session: https://claude.ai/code/ line", "Ann", "a@x.io", None),
])
def test_a_label_is_a_co_author_or_generated_line_or_an_agent_author(message, author, email, tool):
    assert labels.ai_tool(message, author, email) == tool


@pytest.mark.parametrize("line, tool", [
    ("Co-Authored-By: Oz <oz-agent@warp.dev>", "warp"),
    ("Co-Authored-By: Warp <agent@warp.dev>", "warp"),
    ("Co-authored-by: warp-agent-staging[bot] <240773466+warp-agent-staging[bot]@users.noreply.github.com>", "warp"),
    ("Co-authored-by: Junie <junie@jetbrains.com>", "junie"),
    ("Co-authored-by: factory-droid[bot] <138933559+factory-droid[bot]@users.noreply.github.com>", "droid"),
    ("Co-authored-by: multica-agent <github@multica.ai>", "other AI"),
    ("Co-authored-by: open-swe[bot] <open-swe@users.noreply.github.com>", "other AI"),
    ("Co-authored-by: sisyphus-dev-ai <sisyphus-dev-ai@users.noreply.github.com>", "other AI"),
    ("Generated-by: Claude Code (Claude Opus 5.5)", "claude"),
    ("Generated-by: Claude <noreply@anthropic.com>", "claude"),
    ("Generated-by: OpenAI Codex (GPT-6)", "codex"),
    ("Generated-by: Cursor (Claude Opus 4.8)", "cursor"),
    ("Generated-by: GLM-5.3-Flash (ZCode)", "other AI"),
    ("Assisted by: Claude Opus 5.5", "claude"),
    ("AI-assisted-by: gpt-6", "other AI"),
    ("AI-assisted: Codex", "codex"),
    ("Assisted-by: pi:llama.cpp/Qwen3.8-27B", "other AI"),
    ("Authored-with: Claude (Claude Code)", "claude"),
    # people, and tools that are not AI
    ("Co-authored-by: Junie Smith <junie@smith.org>", None),
    ("Co-authored-by: Oz Cohen <oz@warp.dev>", None),
    ("Authored-by: Devin Petersohn <devin@x.org>", None),
    ("Assisted by: Junie Smith <junie@smith.org>", None),
    ("Generated-by: protoc-gen-go v1.36", None),
    ("Generated by: scripts/release.sh", None),
    ("Assisted-by: Coccinelle", None),
    ("AI-assisted: no", None),
    ("Reported-by: Claude Martin <c@x.org>", None),
])
def test_less_common_credit_lines(line, tool):
    assert labels.ai_tool(f"fix: y\n\nBody text.\n\n{line}\n", "Ann", "a@x.io") == tool


def test_dependency_and_ci_bots_are_not_coding_agents():
    assert labels.is_other_bot("dependabot[bot]", "x") and labels.is_other_bot("renovate", "bot@renovateapp.com")
    assert not labels.is_other_bot("Ann", "a@x.io")
    assert labels.ai_tool("x", "copilot-swe-agent[bot]", "") == "copilot"  # an agent is checked before the bot rule


def test_rows_say_what_was_labelled_and_how_much_was_deleted_later(tmp_path):
    r = Repo(tmp_path / "repo")
    r.commit({"base.py": "print('base line here')\n"}, "base", days_ago(120))
    t = days_ago(90)
    kept = r.commit({"kept.py": LINES}, "feat: kept (#1)\n\nCo-Authored-By: Claude <noreply@anthropic.com>", t)
    redone = r.commit({"redo.py": LINES}, "feat: soon redone (#2)", t + 100)
    half = "".join(LINES.splitlines(keepends=True)[:5]) + "replacement_line_number_one = 1\n"
    r.commit({"redo.py": half}, "fix: rewrite half of it (#3)", t + 10 * 86400)  # deletes 5 of its 10 lines after 10 days
    slow = r.commit({"slow.py": LINES.replace("value", "other")}, "feat: redone late\n\nCo-authored-by: Copilot <c@users.noreply.github.com>", t + 200)
    r.commit({"slow.py": "replacement_for_everything = True\n"}, "refactor: replace it", t + 20 * 86400)  # after 14 days, within 30
    docs = r.commit({"README.md": "A long enough line of documentation text here.\n"}, "docs: readme\n\nCo-Authored-By: Claude <noreply@anthropic.com>", t + 300)
    r.git("commit", "-q", "--allow-empty", "-m", "chore: nothing", when=t + 400)
    r.commit({"deps.py": LINES.replace("value", "dep")}, "chore: bump", t + 500)
    r.git("commit", "--amend", "-q", "--no-edit", "--author=dependabot[bot] <bot@users.noreply.github.com>", when=t + 500)
    young = r.commit({"young.py": LINES.replace("value", "young")}, "feat: too new", days_ago(3))

    got = labels.analyze(str(r.path), days_ago(100), days_ago(0))
    rows = {row["sha"]: row for row in got["rows"]}
    assert young not in rows and len(rows) == 6  # base is before the window; the empty and the bot commits are left out
    assert (rows[kept]["tool"], rows[kept]["gone30"], rows[kept]["code"]) == ("claude", 0.0, True)
    assert (rows[redone]["tool"], rows[redone]["gone14"], rows[redone]["gone30"], rows[redone]["fixed"]) == (None, 0.5, 0.5, True)
    assert (rows[slow]["tool"], rows[slow]["gone14"], rows[slow]["gone30"], rows[slow]["fixed"]) == ("copilot", 0.0, 1.0, False)
    assert rows[docs]["tool"] == "claude" and rows[docs]["code"] is False
    assert got["bots_left_out"] == 1 and got["squash_share"] == pytest.approx(3 / 9, abs=0.01)


# ------------------------------------------------------------------ comparing the groups

def rows(n, tool, share_reworked, added=50):
    k = round(n * share_reworked)
    return [{"tool": tool, "added": added, "gone30": 1.0 if i < k else 0.0, "gone14": 0.0} for i in range(n)]


def test_risk_ratio_compares_like_with_like():
    # in each size band the two groups are reworked equally often, but labelled commits are mostly large
    # and large commits are reworked less: unadjusted it looks like a difference, adjusted there is none
    repo = (rows(100, "claude", 0.10, added=300) + rows(20, "claude", 0.40, added=10)
            + rows(20, None, 0.10, added=300) + rows(100, None, 0.40, added=10))
    crude = labels.risk_ratio({"r": repo}, strata=lambda row: "all")
    assert crude == pytest.approx((18 / 120) / (42 / 120)) and crude < 0.5
    assert labels.risk_ratio({"r": repo}) == pytest.approx(1.0)
    assert labels.risk_ratio({"r": rows(10, "claude", 0.5)}) is None  # nothing to compare with
    assert labels.risk_ratio({"r": rows(10, "claude", 0.5) + rows(10, None, 0.0)}) is None  # the others never had it


def test_interval_resamples_whole_repos_and_verdict_follows_the_fixed_rule():
    half = {f"r{i}": rows(200, "claude", 0.10) + rows(200, None, 0.20) for i in range(12)}
    ratio, ci = labels.risk_ratio(half), labels.interval(half, resamples=400)
    assert ratio == pytest.approx(0.5) and ci[0] == pytest.approx(0.5) and ci[1] == pytest.approx(0.5)
    assert labels.directions(half) == (12, 0, 0)
    assert labels.verdict(ratio, ci, 12, 0, 0) == "reworked less often"
    assert labels.verdict(0.9, (0.85, 0.97), 5, 5, 2) == "about the same"  # excludes 1, but no consistent direction, and inside the margin
    assert labels.verdict(0.7, (0.5, 0.95), 5, 5, 2) == "not shown"  # no consistent direction and too wide to call the same
    assert labels.verdict(1.0, (0.85, 1.2), 4, 4, 4) == "about the same"
    assert labels.verdict(1.1, (0.7, 1.6), 4, 4, 4) == "not shown"
    assert labels.verdict(1.5, (1.2, 1.9), 1, 10, 1) == "reworked more often"
    assert labels.verdict(None, None, 0, 0, 0) == "not shown"
    mixed = {"a": rows(100, "claude", 0.1) + rows(100, None, 0.2), "b": rows(100, "claude", 0.3) + rows(100, None, 0.2),
             "c": rows(100, "claude", 0.2) + rows(100, None, 0.2)}
    assert labels.directions(mixed) == (1, 1, 1)


def test_rework_thresholds_and_windows():
    row = {"gone30": 0.4, "gone14": 0.1}
    assert labels.reworked(row) and not labels.reworked(row, share=0.5) and not labels.reworked(row, days=14)
    assert [labels.size_band(n) for n in (1, 20, 21, 100, 101, 5000)] == ["1 to 20 added lines"] * 2 + ["21 to 100"] * 2 + ["more than 100"] * 2
