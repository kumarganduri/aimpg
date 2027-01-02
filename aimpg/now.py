"""`aimpg now`: which of your AI sessions need you, what they are asking, and whether the work was tested.

People who work with coding agents end up as their pager: they keep opening sessions to ask "is it done?". This reads the
session files Claude Code and Codex already keep on this machine and answers for all of them at once. With `aimpg now install`
Claude Code tells it when an answer ends; if nobody came back after a couple of minutes, you get one notification.

Two things build up with use. How long work usually takes in each folder, so "still working" comes with an expectation. And
which questions you always answer the same way: when you have said yes to every one of a harmless kind, it offers a sentence
that settles it for good. It never does so for publishing, merging, deleting or spending: being asked about those is the point.

It only reads. It never answers a session, and nothing leaves the machine. Session text is shown cut short and cleaned of
control characters, because it can contain anything a web page or a repo said.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

from aimpg import codex_logs, logs

_SERVER = re.compile(r"\b(?:npm|pnpm|yarn|bun|deno)\s+(?:run\s+)?(?:dev|start|serve|preview|storybook)\b|\bvite(?!\s+build)(?=\s|$)|\b(?:tsc|jest|vitest|webpack|rollup|esbuild|tailwindcss|sass|mocha|node)\b[^\n;|&]*\s--watch\b|\bnodemon\b|\bcargo\s+watch\b|\btail\s+-\w*[fF]\b|\bdocker[ -]compose\s+up\b"
                     r"|\b(?:http\.server|runserver|uvicorn|gunicorn|hypercorn|flask\s+run|next\s+dev|rails\s+s(?:erver)?|webpack\s+serve|ng\s+serve|hugo\s+server|jekyll\s+serve|wrangler\s+(?:pages\s+)?dev)\b")
_WAITS = re.compile(r"\bsleep\s+(?:[3-9]\d|\d{3,})\b|(?:^|[;&|(\n])\s*(?:until|while)\b[^\n]*?[;\n]\s*do\b|\bgh\s+run\s+watch\b|\bgh\s+pr\s+checks\b[^\n;|&]*--watch\b")
BAD_FILE = (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError, OverflowError)  # one odd session must not hide the others

STATE = Path.home() / ".aimpg" / "now.json"
QUIET = 10 * 60  # a session in the middle of something that wrote nothing for this long has probably stopped
PING_AFTER = 120
STUCK = 45 * 60  # of 109 waits for a background job that ended by themselves, 106 took 33 minutes or less; of 10 past this point, 7 needed the person
AWAY = 10 * 60  # back at the Mac after this long, a notification from before has come and gone
LOOK_AGAIN = 30
NOT_STARTED = 45  # a command that has not begun after this long is waiting for a permission; nine in ten begin within 10 seconds
_NO_START = ("Read", "Glob", "Grep", "WebSearch", "WebFetch", "ToolSearch", "Agent", "Task", "SendUserFile", "ListAgents", "Skill", "TodoWrite")  # Claude Code does not always note when these begin
_QUICK = {"Read", "Glob", "Grep", "ToolSearch", "TodoWrite", "ListAgents", "Skill"}  # one of these still open after a while is queued behind something, not at work
RULES = Path.home() / ".claude" / "CLAUDE.md"  # what you ask of every session
APP_SESSIONS = Path.home() / "Library" / "Application Support" / "Claude" / "claude-code-sessions"
LATE = 5  # a few rows are written later than their time says, so one old row does not mean we have read back far enough
FIRST_READ, MOST_READ = 1 << 19, 1 << 26
SHOW = 8
JOB_FORGOTTEN = 2 * 3600  # a background job that ran this long after the answer is a server, not work
TESTS_SAY = {"passed": "tests passed after the last edit", "failed": "the last tests FAILED", "unclear": "tests ran after the last edit, result unclear", "not run": "no tests run since the last edit"}
MOST_SHOWN = 4000  # characters of a command that waits for a permission
KEPT = 30  # days an unanswered question stays on the list
HABITS = 5  # raise it when learn() starts to keep something else
SETTLED_AFTER = 10  # this many yeses, and no other answer, before offering to settle a question

_NOT_TYPED = re.compile(r"^\s*(?:<(?:task-notification|command-|local-command|bash-)|\[SYSTEM NOTIFICATION|\[MESSAGE FROM NON-USER|\[Request interrupted|Another Claude session|This session is being continued|Caveat:|Base directory for this skill|Stop hook feedback|Tool loaded\.)", re.I)
_BY_THE_APP = re.compile(r"^\W*(?:Something went wrong|The app was quit) while you were working\.\s*Please continue\b", re.I)
_INTERRUPTED = re.compile(r"^\s*\[Request interrupted", re.I)
_COMMAND = re.compile(r"<command-name>\s*(/[\w:.-]+)\s*</command-name>")
_ITS_OWN = {"/clear", "/compact", "/model", "/config", "/cost", "/help", "/status", "/resume", "/login", "/logout", "/permissions", "/hooks", "/mcp", "/memory", "/fast", "/effort", "/exit", "/quit", "/context", "/usage", "/doctor", "/agents", "/theme", "/vim", "/rename", "/export", "/add-dir", "/ide"}
_RUNNERS = {"pytest", "py.test", "tox", "nox", "jest", "vitest", "mocha", "rspec", "phpunit", "ctest"}
_TOOLS = {"npm", "pnpm", "yarn", "bun", "deno", "cargo", "go", "swift", "dotnet", "make", "mvn", "gradle", "gradlew", "mix", "rake", "flutter", "dart", "xcodebuild"}
_WRAPPERS = {"uv", "uvx", "poetry", "pipenv", "hatch", "npx", "bunx", "pnpm", "yarn", "bundle", "time", "timeout", "nice", "env", "sudo", "xvfb-run", "caffeinate", "coverage", "command", "exec"}
_NOT_A_RUN = {"install", "i", "add", "ci", "uninstall", "remove", "create", "init", "publish", "exec", "build", "commit"}
_TARGET = re.compile(r"^:?(?:[\w-]+:)*(?:test|tests|nextest)(?:[:_.-][\w:.-]*)?$", re.I)
_CHECKS = {"make", "gradle", "gradlew", "mix"}  # where "check" runs the tests; for cargo, deno and most npm scripts it does not
_QUOTED = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'[^']*'|(?:^|(?<=\s))#[^\n]*", re.S)
LONGEST = 50_000  # characters of one command that are looked at
_FAILED = re.compile(r"(?m)\b[1-9]\d* (?:failed|failing|failures?)\b|\b[1-9]\d* errors? in \d|^[ \t]*(?:FAILED|FAIL)\b|test result: FAILED|BUILD FAIL|\*\*\* \[|^[ \t]*not ok\b|^(?:[^\w\n]|ℹ)*(?:fail|cancelled) [1-9]|✖ failing tests|^error: test failed|^[ \t]*Errors[ \t]+[1-9]")
_PASSED = re.compile(r"(?m)\b[1-9]\d* (?:passed|passing)\b|test result: ok|^(?:ok|PASS)\s|BUILD SUCCESS|^OK\b|^(?:[^\w\n]|ℹ)*fail 0\b")  # Node's ℹ counts as a letter
_BROKE = re.compile(r"(?m)^ERROR\b|^E {2,}\S|^(?:\S+:\d+: )?AssertionError\b")  # only the error was printed, without a count
_JOB = re.compile(r"background with ID: (\w+)|/tasks/(\w+)\.output|\(ID: (\w+)\)")
_OVER = re.compile(r"\[exited with code 0\]|<status>completed")
_BADLY = re.compile(r"exit(?:ed with)? code [1-9]|<status>(?!completed)\w")
_LATER = re.compile(r"(?m)^(?:Command (?:running|was moved|did not)\b[^\n]*background|(?:Async agent|Workflow) launched|MCP tool [^\n]*moved to the background)")
_HIDES = re.compile(r"(?:^|[\n;&|(])\s*!\s|=\$\(|=`")  # `! pytest` and `x=$(pytest)` say nothing about the tests by ending well
_REFUSED = re.compile(r"^\W*(?:The user doesn't want to|Permission (?:for|to) )", re.I)
_EDITS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
_TEMP = tuple({tempfile.gettempdir().rstrip("/") + "/", "/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/"})
_TO_YOU = re.compile(r"\b(?:you|your|shall i|should i|can i|may i|want me|would it)\b", re.I)
_YOUR_WORD = re.compile(r"\b(?:only with|needs|waiting (?:for|on)|until (?:I have|I get)|once I have)\b.{0,12}\byour (?:yes|ok(?:ay)?|go[- ]ahead|approval|decision|answer)\b", re.I)
_YES = re.compile(r"^\W*(?:yes|yep|yeah|ok|okay|sure|go ahead|do it|go for it|please do|approved?|sounds good|perfect|great|proceed)\b", re.I)
_NO = re.compile(r"^\W*(?:no|nope|don'?t|do not|stop|wait|not yet|hold)\b", re.I)
# What a question asks for. First match wins, so the ones that must stay a person's decision come first.
KINDS = (
    ("spend money", re.compile(r"\b(?:pay|spend|buy|purchase|paid|cost(?:s|ing)?|\$\d)", re.I), None),
    ("delete something", re.compile(r"\b(?:delete|remove|drop|wipe|erase|reset|overwrite|force[- ]push)\b", re.I), None),
    ("publish or send something", re.compile(r"\b(?:publish|post|send|release|deploy|share|announce|submit|upload|go live|email|reply)\b", re.I), None),
    ("merge or push", re.compile(r"\b(?:merge|push|open (?:a |the )?(?:pull request|pr))\b", re.I), None),
    ("change settings or install", re.compile(r"\b(?:install|setting|permission|config|schedule|upgrade)", re.I), None),
    ("commit locally", re.compile(r"\bcommit\b", re.I), "Commit finished work to a local branch without asking. Still ask before pushing."),
    ("run tests or checks", re.compile(r"\b(?:run|rerun)\b.{0,40}\b(?:tests?|checks?|suite|lint\w*|build)\b", re.I), "Run the tests and checks whenever they are useful, without asking."),
    ("carry on", re.compile(r"\b(?:continue|proceed|carry on|keep going|next step|start on|go on)\b", re.I), "When the next step is clear and can be undone, carry on without asking."),
)


@dataclass
class Session:
    path: str
    id: str
    tool: str
    where: str = ""
    title: str = ""
    kind: str = "working"  # asks, finished, stopped, working
    since: float = 0.0  # when it came to this
    started: float = 0.0  # your last message
    going: float = 0.0  # when this stretch of work began: later than your message when something else set it going again
    text: str = ""
    edited: int = 0
    tests: str = ""  # passed, failed, unclear, not run, or "" when nothing was edited
    likes: str = ""
    extra: dict = field(default_factory=dict)


def clean(text: str, limit: int = 150) -> str:
    """Prose on one line, without Markdown and without anything a terminal would act on."""
    text = re.sub(r"```.*?```|\[([^\]\n]*)\]\([^)\n]*\)", lambda m: m[1] or " ", text[:20_000], flags=re.S)
    text = re.sub(r"(?m)^\s*(?:#+\s+|>\s?|\|)|\|\s*$|`", "", text)
    text = re.sub(r"(?<![\w*/.])(\*{1,3}|_{1,3})(?=[^\s*_])([^\n]{1,300}?)(?<=[^\s*_])\1(?![\w*/.(])", r"\2", text)
    text = re.sub(r"\*\*", "", text)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def exact(text: str) -> str:
    """A command as it is, for someone about to allow it: nothing taken out, and what cannot be shown is shown as its code."""
    return "".join(ch if ch.isprintable() or ch == "\n" else "    " if ch == "\t" else f"\\x{ord(ch):02x}" for ch in text)


def _without_reminders(text: str) -> str:
    out, at = [], 0
    while (i := text.find("<system-reminder>", at)) >= 0 and (j := text.find("</system-reminder>", i)) >= 0:
        out.append(text[at:i])
        at = j + len("</system-reminder>")
    return "".join(out) + text[at:]


def _filed(row: dict) -> str | None:
    """The words of a user message, whoever wrote them; None for the result of a call."""
    if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
        return None
    content = (row.get("message") or {}).get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        content = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    if not isinstance(content, str):
        return None
    return _without_reminders(content).strip()


def restarted(row: dict) -> bool:
    """The Claude app sent this after it, or the session, went down. Nobody typed it, and whatever was running then is gone."""
    return bool(_BY_THE_APP.match(_filed(row) or ""))


def typed(row: dict) -> str | None:
    """What the person typed, or None for everything else that is filed as a user message."""
    if (text := _filed(row)) is None:
        return None
    if (command := _COMMAND.search(text[:2000])) and text.startswith("<command-"):  # a slash command that starts work
        given = re.search(r"<command-args>([^<]*)", text[:20_000])
        return None if command[1] in _ITS_OWN else f"{command[1]} {given[1] if given else ''}".strip()
    return text if text and not _NOT_TYPED.match(text) and not _BY_THE_APP.match(text) else None


def _script(row: dict) -> bool:
    """Started by a script (claude -p, an SDK) or in a temporary folder, as test runs are."""
    return str(row.get("entrypoint") or "").startswith("sdk") or str(row.get("cwd") or "").startswith(_TEMP)


def _rows(data: bytes) -> list[dict]:
    out = []
    for line in data.split(b"\n"):
        if line.startswith(b"{"):
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                continue  # the first line of a block is usually cut in half; the last may still be being written
            if isinstance(row, dict):
                out.append(_in_shape(row))
    return out


def _in_shape(row: dict) -> dict:
    """What the rest relies on: a message is a dict, and what a tool was given is a dict. One odd line must not hide the others."""
    if "message" in row and (not isinstance(row["message"], dict) or row.get("type") not in ("user", "assistant")):
        row["message"] = {}  # other records repeat messages that are in the file already, and would count twice
    blocks = (row.get("message") or {}).get("content")
    for b in blocks if isinstance(blocks, list) else []:
        if isinstance(b, dict) and b.get("type") == "tool_use" and not isinstance(b.get("input"), dict):
            b["input"] = {}
        if isinstance(b, dict) and not isinstance(b.get("text", ""), str):
            b["text"] = ""
    return row


def _begins(path: Path) -> dict:
    """The first line that says where and how a session was started. It may work in other folders later."""
    with path.open("rb") as f:
        return next((r for r in _rows(f.read(1 << 18)) if r.get("cwd")), {})


def tail(path: Path, found, times: int = 1) -> list[dict]:
    """The end of a session file, reading back only until `found(row)` is true for so many rows."""
    size, want = path.stat().st_size, FIRST_READ
    while True:
        with path.open("rb") as f:
            f.seek(max(0, size - want))
            rows = _rows(f.read(want))
        if want >= size or want >= MOST_READ or sum(map(bool, map(found, rows))) >= times:
            return rows
        want *= 4


def bare(command: str) -> str:
    """A command without the text it only carries: here-documents, quoted strings, comments."""
    return _QUOTED.sub(lambda m: "" if m[0].startswith("#") else "Q", logs.without_here(command[:LONGEST]))


def parts_of(command: str) -> list[tuple[list[str], str]]:
    """Each program a command starts, as words, with what follows it: && || ; | & or nothing."""
    text = re.sub(r"\d*[<>]&\d?|&>>?", " ", bare(command).replace("\\\n", " "))
    pieces = re.split(r"(&&|\|\||[;|&\n(){}])", text)
    out = []
    for words, after in zip(pieces[::2], pieces[1::2] + [""]):
        w = words.split()
        while w and (w[0] in ("do", "then", "else", "if", "while", "until", "!") or re.match(r"\w+=", w[0])):
            w.pop(0)
        if w:
            out.append((w, after))
    return out


def is_test(words: list[str]) -> bool:
    name = words[0].rsplit("/", 1)[-1]
    if {"--version", "--help", "--collect-only", "--co"} & set(words):
        return False
    if name in _RUNNERS or (name == "playwright" and "test" in words[1:3]):
        return True
    if re.fullmatch(r"python[\d.]*", name):
        return len(words) > 2 and words[1] == "-m" and words[2] in ("pytest", "unittest", "tox", "nox")
    plain = [w for w in words[1:] if not w.startswith("-")]
    if name in _TOOLS:
        for w in plain[:3]:
            if w in _NOT_A_RUN:
                break
            if _TARGET.match(w) or (name in _CHECKS and w.rsplit(":", 1)[-1] == "check"):
                return True
    if name in _WRAPPERS and not (plain and plain[0] in _NOT_A_RUN - {"exec"}):
        for i in range(1, len(words)):
            if words[i - 1] in ("--with", "--group", "--extra", "add", "install", "remove"):
                continue
            inner = words[i].rsplit("/", 1)[-1]
            if inner in _RUNNERS or inner == "playwright" or (inner in _TOOLS and inner != name) or re.fullmatch(r"python[\d.]*", inner) or (words[i] == "-m" and i + 1 < len(words)):
                return is_test(["python", *words[i:]] if words[i] == "-m" else words[i:])
    return False


def ran_tests(command: str) -> bool:
    return any(is_test(w) for w, _after in parts_of(command))


def edits(command: str) -> bool:
    """Commands that plainly rewrite files in place."""
    return any((w[0] in ("sed", "perl", "gsed") and any(re.match(r"-[a-zA-Z]*i", o) for o in w[1:])) or w[:2] in (["git", "apply"], ["git", "restore"], ["git", "revert"]) or w[0] == "patch" for w, _after in parts_of(command))


def printed(output: object) -> str:
    if isinstance(output, list):
        output = "\n".join(str(b.get("text", "")) for b in output if isinstance(b, dict))
    return re.sub(r"\x1b\[[0-9;]*m", "", output) if isinstance(output, str) else ""  # without colours


def test_result(command: str, output: object, error: bool) -> str:
    """passed, failed or unclear. `pytest | tail` succeeds even when the tests fail, so what was printed counts for more than
    whether the command succeeded, and that counts only when the tests were the last thing the command did."""
    out, parts = printed(output), parts_of(command)
    if _LATER.search(out[:400]):
        return "unclear"  # it has only been started
    last = bool(parts) and is_test(parts[-1][0]) and not parts[-1][1].strip("\n(){} ;") and not _HIDES.search(bare(command))
    if _FAILED.search(out) or (_BROKE.search(out) and not _PASSED.search(out)):
        return "failed"
    if error:
        return "failed" if last else "passed" if _PASSED.search(out) else "unclear"
    return "passed" if last or _PASSED.search(out) else "unclear"


def job_of(command: str, output: str) -> dict:
    """A test run that went on in the background, to be followed by `read_later`. Empty when it did not."""
    m = _JOB.search(output[:1500]) if _LATER.search(output[:400]) else None
    return {"id": m[1] or m[2] or m[3], "over": False} if m else {}


def _ended(job: dict, blocks: object) -> None:
    if job and not job["over"]:
        text = blocks if isinstance(blocks, str) else " ".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict)) if isinstance(blocks, list) else ""
        if "task-notification" in text and job["id"] in text:
            job["over"], job["badly"] = True, bool(_BADLY.search(text))  # stopped halfway, or it says itself that something went wrong


def read_later(job: dict, given: dict, output: str) -> str | None:
    """The result of a background test run, when a later step looked at what it printed. Half a run that looks good is not a pass."""
    if not job or job["id"] not in json.dumps(given):
        return None
    got = test_result("cat x", output, False)
    return got if got == "failed" or (got == "passed" and (job["over"] or _OVER.search(output)) and not job.get("badly") and not _BADLY.search(output)) else None


def question(text: str) -> str | None:
    """What an answer wants decided, if anything: a question to you near its end, or a sentence that waits for your word.

    Checked against how people really replied: wider nets ("tell me…", "if you want…") caught mostly things nobody had to decide."""
    end = re.sub(r"```.*?```", "", text, flags=re.S).strip()
    last = [p for p in re.split(r"\n\s*\n", end) if p.strip()][-2:]
    for back, paragraph in enumerate(reversed(last)):
        paragraph = re.sub(r"([。！？][。！？!?]*[\"'”’」』)）\]*_]*)", r"\1\n", paragraph)  # no space follows these
        parts = [s for s in re.split(r"(?<=[.!?؟])\s+|\n+", paragraph) if s.strip()]
        while len(parts) > 1 and re.fullmatch(r"\W*|\W*[(（][^()（）]{1,40}[)）]\W*", parts[-1]):
            parts.pop()  # "Merge it? (yes/no)", "Merge it? 👍"
        asks = [s for i, s in enumerate(parts) if re.search(r"[?？؟][!！]*[\"'”’」』)）*_\s]*$", s) and ((not back and i == len(parts) - 1) or _TO_YOU.search(s))]  # "Why? A typo." is not for you
        asks = asks or [s for s in parts if not back and _YOUR_WORD.search(s) and not re.match(r"\W*(?:nothing|none|no one)\b", s, re.I)]
        if asks:
            return clean(" ".join(asks), 320)  # two questions in one answer are two decisions
    return None


_YOURS = re.compile(r"\b(?:(?:still )?yours to (?:do|run|send|post|publish|make|press)|(?:still )?(?:waiting|left) (?:for|on) you\b(?! to (?:allow|answer|say))|(?:is|are|still|what's left|unconfirmed)\b[^.]{0,40} on your side|your (?:part|steps|turn|to-?dos?)\b|only you can (?:do|make|sign|press|send|run|post)|you(?:'ll| will)? (?:still )?need to\b|needs you to (?!allow|answer|approve|say|message)|for you to (?:run|press|send|post|publish|sign))|^you do:", re.I)
_NOT_YOURS = re.compile(r"\b(?:nothing|no need|don't|doesn't|won't|didn't|never|not|no longer|if|once|unless|would|could|i can|shows?|session|sessions|agents?|waiting for you to)\b|^\W*\w+ is waiting for you", re.I)


def left_for_you(text: str) -> tuple[str, list[str]] | None:
    """A job an answer leaves to you without asking anything: "press Sync on that page". A heading brings the lines under it along.

    Kept strict: wider nets caught advice and offers."""
    lines = [x for x in (line.strip() for line in re.sub(r"```.*?(?:```|$)", "", text, flags=re.S).splitlines()) if x]
    for i in range(len(lines) - 1, -1, -1):
        for one in re.split(r"(?<=[.!?])\s+", lines[i]):
            words = clean(one, 300)
            if not _YOURS.search(words) or _NOT_YOURS.search(words):
                continue
            heading = words.endswith(":") or lines[i].startswith("#") or bool(re.fullmatch(r"\*\*[^*]+\*\*:?", lines[i]))
            under = []
            for x in lines[i + 1:] if heading else []:
                if x.startswith("#") or len(under) == 3 or (under and not re.match(r"[-*•]|\d+[.)]", x)):
                    break
                under.append(re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", x))
            return (re.sub(r"^[-*•]\s+", "", words).rstrip(":") if under else re.sub(r"^[-*•]\s+", "", words), [re.sub(r"^\d+[.)]\s+", "", clean(u, 300)) for u in under]) if under or not heading else None
    return None


def _in_a_line(left: tuple[str, list[str]]) -> str:
    words, under = left
    return clean(f"{words}: {'; '.join(u.rstrip('.;') for u in under)}" if under else words, 260)


_EVERYDAY = set("about after again also because been before both could from have here into it's just last left like make more need needs next once only open over same still that that's their them then there they this three time today tonight waiting what when which will with would your yours you'll page check minutes".split())


def _marks(text: str) -> tuple[set[str], set[str]]:
    """What a job is about: its words, and the names in it that tell two alike jobs apart (STRIPE_KEY, notes.md, 0.8.1)."""
    names = {w.strip(".").lower() for w in re.findall(r"[\w./-]+", text) if re.search(r"_|\d|[a-z]\.[a-z]|\b[A-Z]{3,}\b", w.strip("."))}
    return {w for w in re.findall(r"[^\W_][\w'-]{3,}", text.lower()) if w not in _EVERYDAY}, names


def _same_job(a: str, b: str) -> bool:
    """The same job in other words. When in doubt they are two: a job shown twice costs less than one that is hidden."""
    (x, names), (y, others) = _marks(a), _marks(b)
    both = len(x & y)
    return a == b or (both >= 2 and both * 2 >= min(len(x), len(y)) and not (names and others and not names & others))


def _job_key(where: str, at: float, job: str) -> list:
    """Enough to know a job again, and nothing of its text or its folder."""
    return [_folder(where), at, hashlib.sha256(job.encode("utf-8", "replace")).hexdigest()[:16]]


def _keys(kept: object, size: int) -> list[list]:
    return [k for k in kept if isinstance(k, list) and len(k) == size and isinstance(k[-2], (int, float))] if isinstance(kept, list) else []


def jobs_left(now: float, ticked: object = None, days: float = 30, root: Path | None = None, until: float = float("inf")) -> list[tuple[str, float, str]]:
    """(project, when, job) for everything agents left to you and you have not ticked off: the newest first, each job once.

    People rarely say that they did one, so nothing is guessed. A job ticked off comes back only if an agent names it again later."""
    root = root or (logs.DEFAULT_ROOT if hasattr(logs, "DEFAULT_ROOT") else Path.home() / ".claude" / "projects")
    found: dict[str, list[tuple[float, str]]] = {}
    for path in root.glob("*/*.jsonl"):
        try:
            if path.stat().st_mtime < now - days * 86400 or _script(began := _begins(path)):
                continue
            new = []
            with path.open("rb") as f:
                for r in (r for line in f if b'"end_turn"' in line for r in _rows(line)):
                    at, blocks = logs.parse_ts(r.get("timestamp")) or 0.0, (r.get("message") or {}).get("content")
                    if r.get("type") != "assistant" or r.get("isSidechain") or not now - days * 86400 <= at <= until or not isinstance(blocks, list):
                        continue
                    if left := left_for_you("\n".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")):
                        new += [(str(began.get("cwd") or r.get("cwd") or ""), at, job) for job in left[1] or [left[0]] if len(_marks(job)[0]) > 1]  # not a mere heading
        except BAD_FILE:
            continue
        for where, at, job in new:
            found.setdefault(where, []).append((at, job))
    ticks = {(k[1], k[3]): k[0] for k in ([when, *key] for when, *key in _keys(ticked, 4))} if ticked else {}
    out = []
    for where, all_ in sorted(found.items(), key=lambda kv: -max(at for at, _job in kv[1])):
        done = [(ticks[key], at, job) for at, job in all_ if (key := (_folder(where), _job_key(where, at, job)[2])) in ticks]
        kept: list[tuple[float, str]] = []
        for at, job in sorted(all_, key=lambda one: -one[0]):
            # two jobs of one message are two jobs, however alike
            if any(job == other or (at != t and _same_job(job, other)) for t, other in kept):
                continue
            if any(at <= when and (job == other or (at != t and _same_job(job, other))) for when, t, other in done):
                continue
            kept.append((at, job))
            out.append((where, at, job))
    return out


def new_jobs(state: dict, now: float, root: Path | None = None) -> str:
    """One line when agents left you something since you last looked at the list. Jobs you saw there are not news."""
    looked = state.get("looked_at") if isinstance(state.get("looked_at"), (int, float)) else 0.0
    jobs = jobs_left(now, state.get("ticked"), root=root)
    fresh = [(where, at, job) for where, at, job in jobs if at > looked]
    if fresh and looked:  # named again since, or in other words: you have seen it
        seen = {tuple(k[::2]) for k in _keys(state.get("seen_jobs"), 3)}
        before = [(where, job) for where, _at, job in jobs_left(looked, None, root=root, until=looked) if (_folder(where), _job_key(where, 0.0, job)[2]) in seen]
        fresh = [f for f in fresh if not any(f[0] == where and _same_job(f[2], job) for where, job in before)]
    if not fresh:
        return ""
    return f"{len(fresh)} job{'s' if len(fresh) != 1 else ''} left for you{' since you last looked' if looked else ''}: aimpg now todo"


def jobs_line(state: dict, now: float) -> str:
    """new_jobs, without reading a month of sessions again when nobody left a job, looked or ticked one off since. Call it after learn()."""
    same = [state.get("left_at"), state.get("looked_at"), len(_keys(state.get("ticked"), 4)), time.strftime("%Y-%m-%d", time.localtime(now))]  # the day: old jobs leave
    kept = state.get("jobs_line")
    if isinstance(kept, list) and len(kept) == 2 and kept[0] == same and isinstance(kept[1], str):
        return kept[1]
    line = new_jobs(state, now)
    keep(lambda fresh: fresh.update(jobs_line=[same, line]))
    return line


def todo(jobs: list[tuple[str, float, str]], now: float, everything: bool = False) -> str:
    if not jobs:
        return "No job is left for you."
    out, more, before, k = ["What your agents left for you to do:"], 0, None, 0
    for i, (where, at, job) in enumerate(jobs, 1):
        k = k + 1 if where == before else 1
        if k == 1:
            out += ["", exact(Path(where).name)[:60] or "a session"]
        before = where
        if k > 5 and not everything:
            more += 1
        else:
            out.append(f"{i:>3}  {job}  ({ago(now - at)} ago)")
    return "\n".join([*out, "", *([f"and {more} older: aimpg now todo --all"] if more else []), "Done already? aimpg now todo 1 2  ticks the first two off."])


def kind_of(ask: str) -> tuple[str, str | None]:
    return next(((name, line) for name, rx, line in KINDS if rx.search(ask)), ("something else", None))


def _only_waits(call: dict) -> bool:
    """A command that is long because it only waits. Claude Code does not always note when a command begins, so for these its
    silence does not mean that they want a permission: of 9 that were silent, 3 did."""
    return bool(_WAITS.search(bare(str(call["input"].get("command") or ""))))


def _held(calls: dict, began: set, now: float, sure: bool = False) -> list[dict]:
    """The calls that wait for a permission: not answered, and never begun although others in this file were noted as they began.

    If anything else in the same turn has begun and not ended, they may only be queued behind that."""
    if not began or any(c["id"] in began or (c["name"] in _NO_START and c["name"] not in _QUICK) for c in calls.values()):
        return []
    waiting = [c for c in calls.values() if c["name"] not in _QUICK]
    if not sure and all(_only_waits(c) for c in waiting):
        return []
    return waiting if waiting and now - waiting[0]["at"] >= NOT_STARTED else []


def _permission(call: dict, more: int = 0) -> str:
    given = call.get("input") if isinstance(call.get("input"), dict) else {}
    what = given.get("description") or given.get("command") or given.get("file_path") or given.get("url") or ""
    name = str(call.get("name")).split("__")[-1].replace("_", " ")
    outside = " OUTSIDE THE SANDBOX" if given.get("dangerouslyDisableSandbox") else ""
    line = " ".join(re.sub(r"\s*\n\s*", " ⏎ ", exact(f"{name}{outside}" + (f", {str(what).strip()}" if what else ""))).split())
    tail_ = f" (and {more} more)" if more else ""
    room = 220 - len(tail_)
    return "Wants your permission: " + (line if len(line) <= room else line[: room - 1] + "…") + tail_


def asked_by_hook(rows: list[dict]) -> dict[str, tuple[float, str]]:
    """Calls that a hook, and not Claude Code itself, wanted a permission for: when, and the reason the hook gave. Claude Code
    writes this down only after you have answered, so it says nothing about a call that still waits."""
    out = {}
    for r in rows:
        a = r.get("attachment") if r.get("type") == "attachment" else None
        said = a.get("stdout") if isinstance(a, dict) and a.get("hookEvent") == "PreToolUse" else None
        if not isinstance(said, str) or '"permissionDecision"' not in said:
            continue
        try:
            d = json.loads(said).get("hookSpecificOutput") or {}
            if d.get("permissionDecision") == "ask":
                out[str(a.get("toolUseID"))] = (logs.parse_ts(r.get("timestamp")) or 0.0, clean(str(d.get("permissionDecisionReason") or "It gave no reason."), 260))
        except (ValueError, AttributeError, RecursionError):
            continue
    return out


def asked_for(call: dict) -> list[str]:
    """Everything a waiting call would do, for the person about to allow it. Nothing is left out without saying so."""
    given = call.get("input") if isinstance(call.get("input"), dict) else {}
    out = []
    for key in sorted(given, key=lambda k: (k not in ("command", "file_path", "url"), k == "description")):
        value = given[key] if isinstance(given[key], str) else json.dumps(given[key], ensure_ascii=False)
        lines = exact(value[:MOST_SHOWN]).splitlines() or [""]
        out += lines if key == "command" else [f"{key}: {lines[0]}", *(f"  {line}" for line in lines[1:])]
        if len(value) > MOST_SHOWN:
            out.append(f"… CUT: {len(value) - MOST_SHOWN} more characters. Read the rest in the session before you allow it.")
    return out


def ends(given: dict) -> bool:
    """Whether a background command is work that will end, rather than a server left running."""
    command = str(given.get("command") or "")
    return not _SERVER.search(bare(command)) or (ran_tests(command) and "--watch" not in command)


def older_jobs(path: Path, before: float, now: float) -> dict[str, str]:
    """Background jobs begun before your last message that have not reported back. "Is it live yet?" does not end what it asks about."""
    going: dict[str, float] = {}
    asked: dict[str, dict] = {}
    for r in tail(path, lambda r: r.get("type") in ("user", "assistant") and "message" in r and 0 < (logs.parse_ts(r.get("timestamp")) or 0) < now - JOB_FORGOTTEN, LATE):
        at, blocks = logs.parse_ts(r.get("timestamp")) or 0.0, (r.get("message") or {}).get("content")
        if r.get("isSidechain"):
            continue
        if r.get("type") == "user" and restarted(r):
            going.clear()
        for b in blocks if isinstance(blocks, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                asked[str(b.get("id"))] = b["input"]
            elif isinstance(b, dict) and b.get("type") == "tool_result" and not b.get("is_error") and at < before:
                given = asked.get(str(b.get("tool_use_id")), {})
                if (given.get("run_in_background") or _LATER.search(printed(b.get("content"))[:400])) and ends(given):
                    going[str(b.get("tool_use_id"))] = at
        if going and r.get("type") in ("user", "queue-operation", "attachment"):  # not a command of its own that only mentions one
            raw = json.dumps(r)
            if "task-notification" in raw:
                for job in [j for j in going if f"<tool-use-id>{j}<" in raw]:
                    del going[job]
    return {job: _label(asked.get(job, {})) for job, at in going.items() if now - at < JOB_FORGOTTEN}


def _label(given: dict) -> str:
    return clean(str(given.get("description") or given.get("command") or "a background job"), 90)


def claude_session(path: Path, now: float, asked: bool = False) -> Session | None:
    """`asked`: Claude Code has just said itself that it wants a permission."""
    rows = tail(path, lambda r: typed(r) is not None)
    at = max((i for i, r in enumerate(rows) if typed(r) is not None), default=None)
    s = Session(str(path), path.stem, "Claude Code")
    for r in rows:
        s.title = str(r.get("customTitle") or r.get("title") or s.title) if r.get("type") == "custom-title" else s.title
        s.where = str(r.get("cwd") or s.where)
    if _script(_begins(path)):
        return None  # nobody is expected to come back to it
    if at is None:
        if path.stat().st_size <= MOST_READ:
            return None  # nobody has typed anything
        at = 0  # your last message is further back than we read
    turn = [r for r in rows[at:] if r.get("type") in ("user", "assistant") and not r.get("isSidechain")]
    if not turn:
        return None
    s.started = s.going = s.since = logs.parse_ts(turn[0].get("timestamp")) or 0.0
    began = {r.get("toolUseId") for r in rows if r.get("type") == "call-started"}
    s.extra["app"] = any(r.get("entrypoint") == "claude-desktop" for r in turn)
    said: dict[str, str] = {}
    calls: dict[str, dict] = {}
    jobs: dict[str, str] = {}
    testing: dict = {}
    files, last_edit, last_test, tested, ended, step, message, error, cut = set(), -1, -1, "passed", False, 0, "", False, False
    for r in turn:
        s.since = logs.parse_ts(r.get("timestamp")) or s.since
        m = r.get("message") or {}
        blocks = m.get("content")
        if r["type"] == "user":
            if ended and not jobs and not r.get("isMeta"):
                s.going = s.since  # it had answered, and nothing of its own was still running
            if restarted(r):
                calls.clear(), jobs.clear(), testing.clear()
                error = cut = False
                s.going = s.since  # the hours it was down are not work
            raw = blocks if isinstance(blocks, str) else json.dumps(blocks) if jobs else ""
            for job in [j for j in jobs if "task-notification" in raw and str(j) in raw]:
                del jobs[job]
            _ended(testing, blocks)
            for b in blocks if isinstance(blocks, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    call = calls.pop(b.get("tool_use_id"), None)
                    said_back, failed = printed(b.get("content")), bool(b.get("is_error"))
                    if call is None or (failed and _REFUSED.match(said_back)):
                        continue
                    if not failed and (call["input"].get("run_in_background") or _LATER.search(said_back[:400])) and ends(call["input"]):
                        jobs[call["id"]] = _label(call["input"])
                    tested = read_later(testing, call["input"], said_back) or tested
                    if call["name"] in _EDITS and not failed:
                        files.add(call["input"].get("file_path") or call["input"].get("notebook_path"))
                        last_edit = call["step"]
                    elif call["name"] == "Bash":
                        command = str(call["input"].get("command"))
                        if edits(command) and not failed:
                            last_edit = call["step"]
                        if ran_tests(command):
                            last_test, tested = call["step"], test_result(command, b.get("content"), failed)
                            testing = job_of(command, said_back)
            if not r.get("isMeta"):
                ended = False
            first = blocks[0] if isinstance(blocks, list) and blocks else blocks
            cut = cut or bool(_INTERRUPTED.match(str(first.get("text") or "") if isinstance(first, dict) else str(first or "")))
            continue
        cut = False
        error = bool(r.get("isApiErrorMessage"))
        for b in blocks if isinstance(blocks, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and str(b.get("text") or "").strip():
                message = str(m.get("id"))
                said[message] = said.get(message, "") + b["text"] + "\n"
            elif b.get("type") == "tool_use":
                step += 1
                name, given = b.get("name"), b.get("input") if isinstance(b.get("input"), dict) else {}
                call = {"step": step, "name": name, "input": given, "id": b.get("id"), "at": logs.parse_ts(r.get("timestamp")) or s.since}
                calls[b.get("id")] = call
        ended = m.get("stop_reason") in ("end_turn", "stop_sequence") and bool(said)
    text = said.get(message, "")
    s.edited = len(files)
    if files:
        s.tests = "not run" if last_test < last_edit else tested
    asking = question(text) if ended else None
    pending = next((c for c in calls.values() if c["name"] in ("AskUserQuestion", "ExitPlanMode")), None)
    if cut:  # before the rest: what it was doing when it was stopped is not waiting for anything
        s.kind, s.text = "stopped", "It was interrupted, and waits for your next message."
        s.extra["cut"] = True
    elif pending:
        asked = pending["input"].get("questions")
        first = asked[0] if isinstance(asked, list) and asked and isinstance(asked[0], dict) else {}
        s.kind, s.text = "asks", clean(str(first.get("question") or "It wants you to approve its plan."), 220)
    elif held := _held(calls, began, now, asked):
        s.kind, s.since, s.text = "asks", held[0]["at"], _permission(held[0], len(held) - 1)
        s.extra["permission"] = [c["id"] for c in held]
    elif error:
        s.kind, s.text = "stopped", clean(text) or "It hit an error."
    elif asking:
        s.kind, s.text = "asks", asking  # even while a job of its own still runs
        s.extra["jobs"] = bool(jobs) and now - s.since < JOB_FORGOTTEN
    elif ended and now - s.since < JOB_FORGOTTEN and (own := jobs or older_jobs(path, s.started, now)):
        s.kind, s.text = "working", "waiting for its own background job, then it goes on by itself"
        s.extra["job"] = next(iter(own.values()))
        if now - s.since >= STUCK:
            s.text = f"waiting {ago(now - s.since)} for its own job, which may be stuck: {s.extra['job']}"
    elif ended:
        s.kind, s.text = "finished", clean(text)
        if left := left_for_you(text):
            s.extra["left"] = _in_a_line(left)
    elif now - s.since > QUIET:
        s.kind, s.text = "stopped", "It went quiet in the middle: closed, waiting for a permission, or on a very long command."
    elif began and now - s.since >= NOT_STARTED and (call := next((c for c in calls.values() if c["id"] not in began and _only_waits(c)), None)):
        s.text = f"waiting: a command that only waits, or one that wants your permission: {_label(call['input'])}"
    else:
        s.text = clean(text) if text else ""
    return s


_SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "pwsh", "powershell", "cmd"}


def _codex_by_hand(head: dict) -> bool:
    """False for a Codex session a script or another agent started: nobody is expected to come back to it."""
    source = head.get("source")
    if head.get("thread_source") in ("subagent", "guardian_review", "memory_consolidation"):
        return False
    if source in ("exec", "mcp") or head.get("originator") == "codex_exec" or str(head.get("cwd") or "").startswith(_TEMP):
        return False
    return not (isinstance(source, dict) and ("subagent" in source or "internal" in source))


def codex_steps(rows: list[dict], by_end: bool = False) -> list[dict]:
    """What Codex did, in the shape of a Claude Code session, so that both are read by the same rules.

    Only newer Codex files (history_mode "paginated") keep whole commands with how they ended. A command counts from when it
    began, an edit from when it was done: a test run that began before an edit says nothing about it. `by_end` files commands under when they ended instead."""
    steps: list[tuple[float, str, dict, str, bool, str]] = []
    for r in rows:
        p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        item = p.get("item")
        if r.get("type") != "event_msg" or p.get("type") != "item_completed" or not isinstance(item, dict) or item.get("status") == "declined":
            continue
        at, began = logs.parse_ts(r.get("timestamp")) or 0.0, p.get("started_at_ms")
        if item.get("type") == "CommandExecution" and item.get("source") != "unified_exec_interaction":  # that is typing into one already counted
            words = item.get("command")
            if not isinstance(words, list) or not words or not all(isinstance(w, str) for w in words):
                continue
            shell = re.sub(r"\.exe$", "", re.split(r"[/\\]", words[0])[-1].lower())
            command = words[-1] if shell in _SHELLS and len(words) > 2 and re.fullmatch(r"-\w*c|-command|/c", words[-2], re.I) else shlex.join(words)
            where = unquote(re.sub(r"^file://[^/]*", "", str(item.get("cwd") or "")))
            out, code = item.get("aggregated_output"), item.get("exit_code")
            out = out if isinstance(out, str) else ""
            failed = code != 0 if isinstance(code, int) else item.get("status") != "completed"
            if not isinstance(code, int) and ran_tests(command):  # it does not say how the tests ended, so only what they printed counts
                failed = (said := test_result("cat x", out, False)) == "failed"
                out = "Command running in the background" if said == "unclear" else out
            sane = not by_end and isinstance(began, (int, float)) and not isinstance(began, bool) and 0 < began / 1000 <= at
            steps.append((began / 1000 if sane else at, "Bash", {"command": command}, where, failed, out))
        elif item.get("type") == "FileChange" and isinstance(item.get("changes"), dict):
            steps += [(at, "Edit", {"file_path": str(f)}, "", item.get("status") == "failed", "") for f in item["changes"]]
    out_rows: list[dict] = []
    for i, (at, name, given, where, failed, out) in enumerate(sorted(steps, key=lambda s: s[0])):
        when = datetime.fromtimestamp(at, timezone.utc).isoformat()
        out_rows.append({"type": "assistant", "timestamp": when, "cwd": where, "message": {"content": [{"type": "tool_use", "id": f"c{i}", "name": name, "input": given}]}})
        out_rows.append({"type": "user", "timestamp": when, "cwd": where, "message": {"content": [{"type": "tool_result", "tool_use_id": f"c{i}", "content": out, "is_error": failed}]}})
    return out_rows


def _edited_and_tested(rows: list[dict]) -> tuple[int, str]:
    """How many files these steps changed, and how the tests stand since the last change."""
    files, tests = set(), ""
    for call, back in zip(rows[::2], rows[1::2]):
        use, got = call["message"]["content"][0], back["message"]["content"][0]
        if use["name"] == "Edit":
            if not got["is_error"]:
                files.add(use["input"]["file_path"])
                tests = "not run"
            continue
        command = use["input"]["command"]
        if edits(command) and not got["is_error"]:
            tests = "not run"
        if ran_tests(command):
            tests = test_result(command, got["content"], got["is_error"])
    return len(files), tests if files else ""


def codex_session(path: Path, now: float) -> Session | None:
    def person(r):
        p = r.get("payload") or {}
        if r.get("type") != "response_item" or p.get("type") != "message" or p.get("role") != "user":
            return False
        return any((b.get("text") or "").strip() and not (b.get("text") or "").lstrip().startswith(("<", "# AGENTS")) for b in p.get("content") or [] if isinstance(b, dict))

    rows = tail(path, person)
    at = max((i for i, r in enumerate(rows) if person(r)), default=None)
    if at is None:
        return None
    s = Session(str(path), path.stem[-36:], "Codex")
    with path.open("rb") as f:
        head = _rows(f.readline())
    meta = head[0].get("payload") if head and isinstance(head[0].get("payload"), dict) else {}
    if not _codex_by_hand(meta):
        return None
    s.where = str(meta.get("cwd") or "")
    s.started = s.going = logs.parse_ts(rows[at].get("timestamp")) or 0.0
    if meta.get("history_mode") == "paginated":
        s.edited, s.tests = _edited_and_tested(codex_steps(rows[at:]))
    done, failed, text = False, False, ""
    for r in rows[at:]:
        s.since = logs.parse_ts(r.get("timestamp")) or s.since
        p = r.get("payload") or {}
        if r.get("type") == "event_msg" and p.get("type") == "task_complete":
            done, text = True, p.get("last_agent_message") or text
        elif r.get("type") == "event_msg" and p.get("type") == "task_started":
            if done:
                s.going = s.since
            done = failed = False
        elif r.get("type") == "event_msg" and p.get("type") in ("error", "turn_aborted"):
            failed = True
        elif r.get("type") == "response_item" and p.get("type") == "message" and p.get("role") == "assistant":
            text = " ".join(b.get("text") or "" for b in p.get("content") or [] if isinstance(b, dict))
    if done:
        ask = question(text)
        s.kind, s.text = ("asks", ask) if ask else ("finished", clean(text))
    elif failed or now - s.since > QUIET:
        s.kind, s.text = "stopped", "It stopped in the middle."
    return s


def look(hours: float = 24, now: float | None = None) -> list[Session]:
    now = time.time() if now is None else now
    out = []
    root = logs.DEFAULT_ROOT if hasattr(logs, "DEFAULT_ROOT") else Path.home() / ".claude" / "projects"
    sources = [(p, claude_session) for p in root.glob("*/*.jsonl")] + [(p, codex_session) for p in codex_logs.iter_files()]
    for path, read in sources:
        try:
            if now - path.stat().st_mtime > hours * 3600:
                continue
            s = read(path, now)
        except BAD_FILE:
            continue  # removed while we were looking, or not in a shape we know
        if s and now - s.since <= hours * 3600:
            out.append(s)
    return out


def any_session() -> bool:
    return any(True for _ in logs.DEFAULT_ROOT.glob("*/*.jsonl")) or any(True for _ in codex_logs.iter_files())


def current(hours: float | None, now: float) -> list[Session]:
    """The last day, and questions from before it: an answer you still owe does not go away overnight. A permission does: its session has been closed since."""
    if hours is not None:
        return look(hours, now)
    return [s for s in look(24 * KEPT, now) if now - s.since <= 24 * 3600 or (s.kind == "asks" and not s.extra.get("permission"))]


# ------------------------------------------------------------------ what builds up with use

def load_state() -> dict:
    try:
        got = json.loads(STATE.read_text())
        return got if isinstance(got, dict) and got.get("v") == 1 else {"v": 1}
    except (OSError, ValueError):
        return {"v": 1}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(f".{STATE.name}.{os.getpid()}")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, STATE)


def change_state(change) -> dict:
    """Read, change and write the state with nobody else in between: a notification may be doing the same."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with STATE.with_name(f".{STATE.name}.lock").open("w") as lock:
        try:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass  # Windows, or a disk without locks: as good as it was
        state = load_state()
        change(state)
        try:
            save_state(state)
        except OSError as e:
            e.filename = e.filename or str(STATE)  # a full disk does not say which file, and the command line shows a crash then
            raise
    return state


_UNSAVED: list[bool] = []  # this command could not write its notes, and has said so


def keep(change) -> dict:
    """change_state for what only makes the next call better: when the notes cannot be written, you still get your answer."""
    try:
        return change_state(change)
    except OSError as e:
        if not _UNSAVED:
            print(f"aimpg could not write its notes ({e.strerror or e}: {STATE.parent}), so these numbers will not work in the next command, or mean another session there.", file=sys.stderr)
        _UNSAVED.append(True)
        state = load_state()
        change(state)
        return state


def keep_habits(learned: dict):
    return lambda state: state.update({k: learned[k] for k in ("habits", "files", "answers", "took", "waits", "typed", "left_at") if k in learned})


def _new_lines(path: Path, at: int):
    """Whole lines after `at`, one at a time (session files reach hundreds of MB), and a cell with how many bytes they were."""
    length = [0]

    def lines():
        with path.open("rb") as f:
            f.seek(at)
            for line in f:
                if not line.endswith(b"\n"):
                    return  # still being written: next time
                length[0] += len(line)
                yield line

    return lines(), length


def _folder(where: object) -> str:
    """A folder as a key that does not say which folder: names of folders can be names of clients."""
    return hashlib.sha256(str(where or "").encode("utf-8", "replace")).hexdigest()[:16]


def _learn_one(path: Path, files: dict, answers: dict, took: dict, waits: dict, times: set, days: float, now: float) -> float:
    """Adds what is new in one file. Returns when an agent last left a job for you in those lines, or 0."""
    left = 0.0
    stat = path.stat()
    mark = files.get(path.stem) or {"at": 0}
    if now - stat.st_mtime > days * 86400 or stat.st_size <= mark["at"]:
        return left
    if _script(_begins(path)):
        files[path.stem] = {"at": stat.st_size}
        return left
    new, length = _new_lines(path, mark["at"])
    for line in new:
        if b'"type":"user"' not in line and b'"stop_reason":"end_turn"' not in line and b'"type": "user"' not in line and b'"stop_reason": "end_turn"' not in line:
            continue
        try:
            r = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(r, dict) or r.get("isSidechain"):
            continue
        ts = logs.parse_ts(r.get("timestamp")) or 0.0
        if r.get("type") == "assistant":
            text = "\n".join(str(b.get("text") or "") for b in (r.get("message") or {}).get("content") or [] if isinstance(b, dict) and b.get("type") == "text")
            if text.strip():
                if mark.get("began"):
                    t, began = took.setdefault(_folder(r.get("cwd")), []), mark.pop("began")
                    if not mark.get("copy"):
                        t.append(round(ts - began))
                        del t[:-30]
                mark["ended"] = ts
                if ts > left and left_for_you(text):
                    left = ts
                ask = question(text)
                mark["ask"] = kind_of(ask)[0] if ask else None
            continue
        text = typed(r)
        if text is None:
            if not r.get("isMeta") and "tool_result" not in str((r.get("message") or {}).get("content"))[:200]:
                mark.pop("ended", None)  # something other than the person set it going again
                if restarted(r):
                    mark.pop("began", None)  # the hours it was down are not work
            continue
        key = round(ts, 3)
        mark["copy"] = key in times  # a resumed or copied session repeats what another file already told us
        if mark.get("ended") and not mark["copy"]:
            gap = ts - mark["ended"]
            if 0 <= gap < 4 * 3600:  # longer than that is sleep or a break, not work kept waiting
                day = time.strftime("%Y-%m-%d", time.localtime(ts))
                waits.setdefault(day, []).append(round(gap))
            if mark.get("ask"):
                a = answers.setdefault(mark["ask"], {"yes": 0, "no": 0, "other": 0})
                a["yes" if _YES.match(text) else "no" if _NO.match(text) else "other"] += 1
        if not text.startswith("<scheduled-task"):  # nobody was there
            times.add(key)
        mark.update(began=ts)
        mark.pop("ended", None), mark.pop("ask", None)
    mark["at"] += length[0]
    files[path.stem] = mark
    return left


def learn(state: dict, root: Path | None = None, days: float = 45, now: float | None = None) -> dict:
    """Read what is new in Claude Code's sessions since last time: how you answered questions, how long work took, how long it
    waited for you. Keeps counts and times, never text."""
    now = time.time() if now is None else now
    root = root or (logs.DEFAULT_ROOT if hasattr(logs, "DEFAULT_ROOT") else Path.home() / ".claude" / "projects")
    if state.get("habits") != HABITS:  # first run, or kept in an older way: read the past again, from nothing
        for k in ("files", "answers", "took", "waited", "waits", "typed", "left_at"):
            state.pop(k, None)
        state["habits"] = HABITS
    files, answers, took, waits = (state.setdefault(k, {}) for k in ("files", "answers", "took", "waits"))
    times = set(state.setdefault("typed", []))
    for path in root.glob("*/*.jsonl"):
        try:
            state["left_at"] = max(state.get("left_at") or 0.0, _learn_one(path, files, answers, took, waits, times, days, now))
        except BAD_FILE:
            continue
    state["typed"] = sorted(times)[-5000:]
    for day in sorted(waits)[:-60]:
        del waits[day]
    return state


def usual(state: dict, where: str) -> float | None:
    t = (state.get("took") or {}).get(_folder(where)) or []
    return statistics.median(t) if len(t) >= 5 else None


def settle(state: dict) -> list[tuple[str, int, str]]:
    """Harmless questions that always got a yes: (kind, how many times, the sentence that settles it)."""
    out, already = [], rules()
    for name, _rx, line in KINDS:
        a = (state.get("answers") or {}).get(name)
        if line and line not in already and a and a["yes"] >= SETTLED_AFTER and not a["no"] and not a["other"]:
            out.append((name, a["yes"], line))
    return out


# ------------------------------------------------------------------ showing it

def ago(seconds: float) -> str:
    m = seconds / 60
    return "just now" if m < 1 else f"{m:.0f} min" if m < 90 else f"{m / 60:.0f} h" if m < 48 * 60 else f"{m / 1440:.0f} days"


def _name(s: Session) -> str:
    return clean(s.title, 40) if s.title else exact(Path(s.where).name)[:60] or s.tool


def needs_you(sessions: list[Session], seen: dict | None = None, done: dict | None = None) -> list[Session]:
    """`seen` hides what is finished; `done` hides one session whatever it asks. Both only until something new happens in it."""
    order = {"asks": 0, "stopped": 1, "finished": 2}
    got = [s for s in sessions if s.kind in order and not (s.kind != "asks" and (seen or {}).get(s.id, 0) >= s.since) and (done or {}).get(s.id, 0) < s.since]
    return sorted(got, key=lambda s: (not s.extra.get("permission"), order[s.kind], s.since, s.id))  # one that cannot go on without you comes first


def still_working(sessions: list[Session]) -> list[Session]:
    return sorted((s for s in sessions if s.kind == "working"), key=lambda s: (s.started, s.id))


def render(sessions: list[Session], state: dict, now: float, everything: bool = False) -> str:
    need = needs_you(sessions, state.get("seen"), state.get("done"))
    busy = still_working(sessions)
    if not need and not busy:
        return "Nothing needs you."
    out = [f"{len(need)} need{'s' if len(need) == 1 else ''} you" if need else "Nothing needs you."]
    words = {"asks": "asks you", "stopped": "stopped", "finished": "finished"}
    for i, s in enumerate(need if everything else need[:SHOW], 1):
        out += ["", f"{i:>2}  {_name(s)}  ·  {words[s.kind]}, {ago(now - s.since)}" + (" ago" if now - s.since >= 60 else ""), f"    {s.text}"]
        if s.extra.get("left") and s.extra["left"] not in s.text:
            out.append(f"    Left for you: {s.extra['left']}")
        facts = []
        if s.edited:
            facts.append(f"{s.edited} file{'s' if s.edited != 1 else ''} changed, " + TESTS_SAY[s.tests])
        if s.kind == "asks" and not s.extra.get("permission"):
            kind, _line = kind_of(s.text)
            a = (state.get("answers") or {}).get(kind)
            if a and kind != "something else" and sum(a.values()) >= 5:
                facts.append(f"you said yes to {a['yes']} of {sum(a.values())} like this ({kind})")
        if facts:
            out.append("    " + "; ".join(facts))
    if len(need) > SHOW and not everything:
        out += ["", f"  and {len(need) - SHOW} more: aimpg now --all"]
    if busy:
        out += ["", f"{len(busy)} still working"]
        for i, s in enumerate(busy, len(need) + 1):
            u = usual(state, s.where)
            out.append(f"{i:>2}  {_name(s)}  ·  {ago(now - s.going)}" + (f", usually {ago(u)}" if u and u >= 60 else "") + (f"  ·  {s.text}" if s.text.startswith("waiting") else ""))
    out += ["", "aimpg now 1  catches you up   ·   open 1  takes you there" + ("   ·   next  goes through them one by one" if len(need) > 1 else "") + ("   ·   done 1  clears it from this list" if need else "")]
    for kind, n, line in settle(state)[:1]:
        out += ["", f"You said yes all {n} times you were asked to {kind}. To stop being asked, add this to your CLAUDE.md:", f"  {line}"]
    return "\n".join(out)


def pick(state: dict, number: int | None, sessions: list[Session], unchanged: bool = False) -> Session | str:
    """The session behind a number on the list you last saw, or why not. The list itself may have moved since; `unchanged` refuses
    a session that did something new after you looked."""
    shown = state.get("shown") or []
    if number is None or not 1 <= number <= len(shown):
        return "Which one? Run aimpg now, then use a number from its list." if shown else "Run aimpg now first: it numbers what needs you."
    was, since = shown[number - 1]
    s = next((s for s in sessions if s.id == was), None)
    if s is None:
        return "That session is no longer there, or older than the list goes back."
    return s if s.since == since or not unchanged else f"Something new happened in {_name(s)} since you looked. Run aimpg now again."


_AT = r"(?m)(?:^|&&|\|\||[;|(])\s*(?:\w+=\S*\s+)*"  # where a command can begin
_GIT = r"git(?:\s+-[cC]\s+(?:\"[^\"]*\"|'[^']*'|[^\s\"']+(?:\"[^\"]*\")?)|\s+(?!-[cC]\s)--?\w[\w-]*(?:=\S+)?)*\s+"  # git and its own options, up to the word that says what it does
_COMMIT = re.compile(_AT + _GIT + r"commit\b(?:[^\n]*?\s(?:-\w*F\s*|--file[= ])-\s*<<-?\s*['\"]?\w+['\"]?[^\n]*\n\s*([^\n]+)|[^\n]*?\s-\w*m\s*(?:\"\$\(cat <<-?\s*['\"]?\w+['\"]?\n\s*([^\n]+)|\"((?:[^\"\\\n]|\\.)+)|'([^'\n]+)))?")
SENT = (  # what leaves the machine, so it is never buried among the commits
    ("push", "pushes", re.compile(_AT + _GIT + r"push\b(?![^\n;|&]*--dry-run)")),
    ("merge on GitHub", "merges on GitHub", re.compile(_AT + r"gh pr merge\b")),
    ("release", "releases", re.compile(_AT + r"gh release create\b")),
    ("package published", "packages published", re.compile(_AT + r"(?:npm|pnpm|yarn|bun|uv|cargo|poetry|twine)\s+(?:publish|upload)\b(?![^\n;|&]*--dry-run)")),
    ("comment or review on GitHub", "comments or reviews on GitHub", re.compile(_AT + r"gh (?:pr|issue) (?:comment|review)\b")),
    ("deploy", "deploys", re.compile(_AT + r"(?:npx\s+)?(?:wrangler|vercel|netlify|fly|flyctl|firebase)\b[^\n;|&]*\sdeploy\b(?![^\n;|&]*--dry-run)")),
)
_PUSHED = re.compile(r"(?m)^\s+(?:[0-9a-f]{7,}\.\.\.?[0-9a-f]{7,}|\* \[new (?:branch|tag)\])\s+\S+ -> \S+\s*$")  # git push says so itself
_PULL = re.compile(r"(?m)^https://github\.com/[\w.-]+/[\w.-]+/pull/\d+(?=\s*$)")


def _codex_words(row: dict) -> tuple[str, str]:
    """(who, what) for one line of a Codex session."""
    p = row.get("payload") or {}
    if row.get("type") != "response_item" or p.get("type") != "message":
        return "", ""
    text = "\n".join(b.get("text") or "" for b in p.get("content") or [] if isinstance(b, dict)).strip()
    return ("", "") if p.get("role") == "user" and text.startswith(("<", "# AGENTS")) else (p.get("role") or "", text)


def sent_out(sent: dict) -> str:
    return "left this machine: " + ", ".join(f"{sent[one]} {one if sent[one] == 1 else many}" for one, many, _rx in SENT if sent.get(one))


def work_done(rows: list[dict], got: dict) -> dict[str, dict]:
    """Adds files, commits, pull requests and the last test result of these lines to `got`. Returns the calls still open."""
    calls: dict[str, dict] = {}
    testing: dict = {}
    for r in rows:
        blocks = (r.get("message") or {}).get("content")
        _ended(testing, blocks)
        for b in blocks if isinstance(blocks, list) and not r.get("isSidechain") else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                calls[b.get("id")] = {**b, "cwd": str(r.get("cwd") or ""), "at": logs.parse_ts(r.get("timestamp")) or 0.0}
            elif b.get("type") == "tool_result" and (call := calls.pop(b.get("tool_use_id"), None)):
                given, failed = call.get("input") or {}, bool(b.get("is_error"))
                got["tests"] = read_later(testing, given, printed(b.get("content"))) or got["tests"]
                if call.get("name") in _EDITS and not failed:
                    f = given.get("file_path") or given.get("notebook_path")
                    if f and f not in got["files"]:
                        got["files"].append(f)
                elif call.get("name") == "Bash":
                    command, out = str(given.get("command")), b.get("content")
                    out, plain = printed(out), bare(command)
                    if failed and _REFUSED.match(out):
                        continue
                    for one, _many, rx in SENT:
                        k = len(rx.findall(plain))
                        if k and (not failed or (one == "push" and _PUSHED.search(out))):
                            got["sent"][one] = got["sent"].get(one, 0) + k
                    if ran_tests(command):
                        got["tests"], testing = test_result(command, out, failed), job_of(command, out)
                    if not failed:
                        count = len(_COMMIT.findall(plain))
                        named = [m[1] or m[2] or m[3] or m[4] or "" for m in _COMMIT.finditer(logs.without_here(command[:LONGEST], titles=True))]
                        got["commits"] += (named + [""] * count)[:count]
                        if count:
                            got.setdefault("in", []).extend(logs.commit_cwds(plain, call["cwd"]))
                            got.setdefault("first", call["at"])
                        if re.search(r"\bgh pr create\b", command):
                            got["pulls"] += [u for u in _PULL.findall(out) if u not in got["pulls"]]
    return calls


def stalls(rows: list[dict], now: float) -> list[tuple[float, float, dict]]:
    """When a session stood still for a permission: (from, until, the call). Read from how long a call took to begin.

    A call that had another one running before it may only have been queued, so it does not count. One that never began is marked
    `open`: the session may still be waiting, or it was closed."""
    asked: dict[str, tuple[float, dict]] = {}
    spoke: list[float] = []
    began: dict[str, float] = {}
    ended: dict[str, float] = {}
    for r in rows:
        at = logs.parse_ts(r.get("timestamp"))
        if not at:
            continue
        if r.get("type") == "call-started":
            began[str(r.get("toolUseId"))] = at
        elif r.get("type") == "user" and (typed(r) is not None or restarted(r)):
            spoke.append(at)
        blocks = (r.get("message") or {}).get("content")
        for b in blocks if isinstance(blocks, list) and not r.get("isSidechain") else []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                asked[str(b.get("id"))] = (at, b)
            elif isinstance(b, dict) and b.get("type") == "tool_result":
                ended[str(b.get("tool_use_id"))] = at
    if not began:
        return []
    out: list[tuple[float, float, dict]] = []
    order = sorted(asked, key=lambda i: asked[i][0])
    for k, i in enumerate(order):
        at, call = asked[i]
        if call.get("name") in _NO_START or call.get("name") in ("AskUserQuestion", "ExitPlanMode") or (i in ended and i not in began):
            continue
        until = began.get(i) or next((x for x in spoke if x > at), now)
        if until - at < NOT_STARTED:
            continue
        near = order[max(0, k - 20):k + 20]
        if any(j != i and (j in began or (asked[j][1].get("name") in _NO_START and asked[j][1].get("name") not in _QUICK)) and began.get(j, asked[j][0]) < until and asked[j][0] <= at + 5 and ended.get(j, now) > at + 5 for j in near):
            continue
        if out and at < out[-1][1]:  # asked together: one wait
            out[-1] = (out[-1][0], max(out[-1][1], until), out[-1][2])
        else:
            out.append((at, until, call if i in began else {**call, "open": True}))
    return out


def _runs(*names: str):
    return lambda command: any(w[0].rsplit("/", 1)[-1] in names for w, _after in parts_of(command))


# What a command that waited had in it, and a sentence that asks the agent to work differently. None of them allows anything.
HOLDS = (
    ("rm", _runs("rm", "rmdir"), "Do not delete files inside a longer command. Leave temporary files where they are; if something must go, delete it in a command of its own, at the very end."),
    ("kill or pkill", _runs("kill", "pkill", "killall"), "Stop a process in a command of its own, never inside a longer one."),
    ("git push or a merge on GitHub", lambda c: any(rx.search(bare(c)) for one, _many, rx in SENT if one in ("push", "merge on GitHub")), "Push and merge in a command of its own, after everything else is done."),
    ("git commit", lambda c: bool(_COMMIT.search(bare(c))), "Commit in a command of its own, not inside a longer one."),
)


_GO_ON = re.compile(r"\bkeep (?:working|going|adding|digging|improving|developing|at it)\b|\bdon'?t stop\b|(?:^|[.,;:!?\n]|\band|\bthen)\s*(?:please\s+)?(?:continue|carry on|proceed|go on)\b|^\W*(?:go|next|what'?s next|what is next|what else)\W*$", re.I)
_DO_NOT = re.compile(r"\b(?:don'?t|do not|never|not|no need to)\s+(?:\w+\s+)?(?:keep|continue|carry|proceed|go on)\b", re.I)
_TELL_ME = re.compile(r"\b(?:let me know|tell me|ping me|notify me) (?:when|once|as soon as)\b", re.I)
_HOW_FAR = re.compile(r"\b(?:is|are|did)\b.{0,30}\b(?:done|ready|live|pushed|merged|finished|over)\b|\b(?:let me know|tell me) (?:when|once)\b|\bwhere are we\b|\bwhat(?:'s| is) the status\b", re.I)
SHORT = 160  # a longer message is work, whatever words it has in it
GOES_ON = "keep going"
CARRY_ON = "When you finish a step, or wait for tests or a review, start the next step that is clear and can be undone instead of stopping."


def messages(now: float, days: float, root: Path | None = None) -> list[tuple[float, str, bool]]:
    """When you typed, what for (yes, go on, go on after it had stopped without asking, how far, other), and whether you asked to be
    told when something is done while a background job of the agent's own was running: it comes back by itself then. Never the words."""
    root = root or (logs.DEFAULT_ROOT if hasattr(logs, "DEFAULT_ROOT") else Path.home() / ".claude" / "projects")
    out, seen = [], set()
    for path in sorted(root.glob("*/*.jsonl")):
        try:
            if now - path.stat().st_mtime > days * 86400 or _script(_begins(path)):
                continue
            last, over = "", False
            jobs: dict[str, float] = {}
            with path.open("rb") as f:
                for line in f:
                    if b'"tool_result"' in line and (b"background" in line or b"Async agent launched" in line):
                        for r in _rows(line):
                            blocks = (r.get("message") or {}).get("content")
                            for b in blocks if isinstance(blocks, list) and not r.get("isSidechain") else []:
                                if isinstance(b, dict) and b.get("type") == "tool_result" and not b.get("is_error") and _LATER.search(printed(b.get("content"))[:400]):
                                    jobs[str(b.get("tool_use_id"))] = logs.parse_ts(r.get("timestamp")) or 0.0
                    if jobs and b"task-notification" in line:
                        jobs = {i: at for i, at in jobs.items() if i.encode() not in line}
                    if (b'"type":"user"' not in line or b'"tool_result"' in line) and b'"type":"text"' not in line:
                        continue
                    for r in _rows(line):
                        if r.get("isSidechain"):
                            continue
                        if r.get("type") == "assistant":
                            m = r.get("message") or {}
                            said = printed([b for b in m.get("content") or [] if isinstance(b, dict) and b.get("type") == "text"])
                            last, over = said or last, m.get("stop_reason") == "end_turn"
                            continue
                        text, at = typed(r), logs.parse_ts(r.get("timestamp")) or 0.0
                        if text is None:
                            over = over and bool(r.get("isMeta"))
                            continue
                        if at > now - days * 86400 and at not in seen and not text.startswith("<scheduled-task"):
                            seen.add(at)  # a copied session repeats it
                            asked, head, short = bool(last and question(last)), text[:400], len(text) <= SHORT
                            out.append((at, "yes" if asked and (_YES.match(head) or re.fullmatch(r"\W*go\W*", head, re.I)) else ("stopped" if over and not asked else "go on") if short and _GO_ON.search(head) and not _DO_NOT.search(head) else "how far" if short and _HOW_FAR.search(head) else "other",
                                        bool(_TELL_ME.search(head)) and any(at - t < JOB_FORGOTTEN for t in jobs.values())))
                        last, over = "", False
        except BAD_FILE:
            continue
    return out


def nudges(now: float, days: float = 7, asked: dict | None = None, root: Path | None = None) -> str:
    """How many of your messages only kept things moving, and a sentence against the ones nobody needed."""
    since = (asked or {}).get(GOES_ON)
    every = messages(now, min(60, max(days, (now - since) / 86400 + days)) if since else days, root)
    kinds = [k for at, k, _soon in every if at > now - days * 86400]
    if len(kinds) < 20:
        return ""
    yes, on, far, stopped = kinds.count("yes"), kinds.count("go on") + kinds.count("stopped"), kinds.count("how far"), kinds.count("stopped")
    out = [f"You typed {len(kinds)} messages. {yes} said yes to a question, {on} told an agent to keep going, {far} asked how far it was."]
    if (soon := sum(1 for at, _k, soon in every if soon and at > now - days * 86400)) >= 3:
        out.append(f"{soon} times you asked to be told when something was done while the agent's own job was already running. It comes back by itself then: no need to type that.")
    if since:
        before = [k for at, k, _soon in every if since - days * 86400 < at <= since]
        after = [k for at, k, _soon in every if at > since]
        if len(before) >= 30 and len(after) >= 30:
            share = lambda v: round(100 * v.count("stopped") / len(v))  # noqa: E731
            out.append(f"Keep-going messages to an agent that had stopped without asking: {share(before)}% of your messages in the week before you asked agents to carry on, {share(after)}% since.")
        elif len(before) >= 30:
            out.append(f"Your CLAUDE.md asks agents to carry on. Too early to say whether it helps: {len(after)} messages so far, 30 needed.")
    elif stopped >= 8:
        out.append(f"{stopped} of the keep-going messages went to an agent that had stopped without asking anything. This may help, in your CLAUDE.md:\n  {CARRY_ON}")
    return "\n".join(out)


def rules() -> str:
    try:
        return " ".join(RULES.read_text(errors="replace").split())
    except OSError:
        return ""


def note_rules(state: dict, now: float) -> None:
    """Since when your CLAUDE.md asks for something suggested here, so that before and after can be compared.

    None means it was already there when we first looked: then nobody knows since when, and nothing is compared."""
    text, known, looked = rules(), state.get("asked") or {}, state.get("looked")
    try:
        written = min(now, RULES.stat().st_mtime)
    except OSError:
        written = now
    since = max(written, looked) if looked else None
    state["asked"] = {name: known[name] if name in known else since for name, advice in [*((h[0], h[2]) for h in HOLDS), (GOES_ON, CARRY_ON)] if advice in text}
    state["looked"] = now


def _waits(paths, first: float, now: float) -> tuple[list[tuple[float, float, str]], list[tuple[float, str]], list[tuple[float, float, str, bool]]]:
    """(from, seconds, command) of every wait that ended, (when, command) of every command, and (when, seconds waited, reason, allowed)
    of every time a hook asked, in these files since `first`.

    A resumed or copied session repeats rows in a second file, so each call counts once."""
    waits, commands, hooks, seen = [], [], [], set()
    for path in paths:
        try:
            if path.stat().st_mtime < first or _script(_begins(path)):
                continue
            with path.open("rb") as f:
                rows = [r for line in f if b'"call-started"' in line or b'"tool_use"' in line or b"permissionDecision" in line or b'"type":"user"' in line or b'"type": "user"' in line for r in _rows(line)]
            if not any(r.get("type") == "call-started" for r in rows):
                continue
            stood = [(a, b, call) for a, b, call in stalls(rows, now) if a > first and not call.get("open") and call.get("id") not in seen]
            new_waits = [(a, b - a, _command(call)) for a, b, call in stood]
            took, began = {call.get("id"): b - a for a, b, call in stood}, {r.get("toolUseId") for r in rows if r.get("type") == "call-started"}
            answered = began | {b.get("tool_use_id") for r in rows if r.get("type") == "user" and isinstance(said := (r.get("message") or {}).get("content"), list) for b in said if isinstance(b, dict)}
            new_hooks = [(at, took.get(i, 0.0), why, i in began) for i, (at, why) in asked_by_hook(rows).items() if at > first and i in answered and i not in seen]
            new_commands, ids = [], set()
            for r in rows:
                blocks = (r.get("message") or {}).get("content") if r.get("type") == "assistant" else None
                for b in blocks if isinstance(blocks, list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") not in seen and b.get("id") not in ids:
                        ids.add(b.get("id"))
                        if b.get("name") == "Bash" and (at := logs.parse_ts(r.get("timestamp")) or 0.0) > first:
                            new_commands.append((at, _command(b)))
        except BAD_FILE:
            continue
        waits += new_waits
        commands += new_commands
        hooks += new_hooks
        seen |= ids
    return waits, commands, hooks


def _by_the_clock(spans: list[tuple[float, float]]) -> float:
    """How long at least one of these (from, seconds) was going on."""
    total, end = 0.0, 0.0
    for a, t in sorted(spans):
        total += max(0.0, a + t - max(a, end))
        end = max(end, a + t)
    return total


def stood_still(now: float, days: float = 7, root: Path | None = None, asked: dict | None = None) -> str:
    """What waiting for permissions cost this week, all sessions together, and what most of the waiting commands had in common."""
    root = root or (logs.DEFAULT_ROOT if hasattr(logs, "DEFAULT_ROOT") else Path.home() / ".claude" / "projects")
    asked = asked or {}
    compare = {name: since for name, since in asked.items() if since}
    first = max(min([now - days * 86400, *(since - days * 86400 for since in compare.values())]), now - 60 * 86400)
    waits, commands, hooks = _waits(sorted(root.glob("*/*.jsonl")), first, now)
    week_ = now - days * 86400
    spans = [(at, t) for at, t, _c in waits if at > week_]
    out = []
    if spans:
        all_, clock = sum(t for _a, t in spans), _by_the_clock(spans)
        both = f"{_span(all_)} added up over all sessions, {_span(clock)} by the clock" if clock < 0.95 * all_ else f"{_span(all_)} in all"
        out.append(f"Agents stood still {len(spans)} time{'s' if len(spans) != 1 else ''} waiting for a permission: {both}, the longest {_span(max(t for _a, t in spans))}.")
        out.append(by_hooks := _by_hooks([h for h in hooks if h[0] > week_], all_))
        known = {h[0]: 0.0 for h in HOLDS if h[0] != "rm"} if by_hooks else {}  # the hook said why: no guessing from the commands, except that deleting apart does help
        out.append(_held_by([c for at, _t, c in waits if at > week_], [c for at, c in commands if at > week_], {**asked, **known}))
    out += [_did_it_help(name, since, waits, commands, days) for name, since in compare.items()]
    return "\n".join(filter(None, out))


def _by_hooks(hooks: list[tuple[float, float, str, bool]], lost: float) -> str:
    """How much of the waiting was asked for by a hook, and how you answered. People often do not know that one of theirs asks."""
    waited = [(t, why) for _at, t, why, _yes in hooks if t]
    total = sum(t for t, _why in waited)
    if len(waited) < 3 or total * 3 < lost:
        return ""
    yes, n = sum(h[3] for h in hooks), len(hooks)
    by: dict[str, list[float]] = {}
    for t, why in waited:
        by.setdefault(why, []).append(t)
    why, times = max(by.items(), key=lambda kv: sum(kv[1]))
    return (f"{len(waited)} of them, {_span(total)}, were asked by a hook: an extra check set up in Claude Code, not Claude Code itself. "
            f"Hooks asked {n} times in all, and you said yes {'every time' if yes == n else f'{yes} times'}. What cost most, {len(times)} wait{'s' if len(times) != 1 else ''} and {_span(sum(times))}:\n  {why}\n"
            "Keep the check or not: that is yours to decide. Without it, such a command runs unless Claude Code itself asks.")


def _did_it_help(name: str, since: float, waits: list, commands: list, days: float) -> str:
    """The week before you asked for it against the time after. It compares; it cannot prove that the sentence did it."""
    has = next((h for n, h, _advice in HOLDS if n == name), None)
    if has is None:
        return ""

    def rates(a: float, b: float) -> tuple[int, float, float]:
        every = [c for at, c in commands if a < at <= b]
        n = len(every) or 1
        return len(every), 100 * sum(map(has, every)) / n, 1000 * sum(a < at <= b for at, _t, _c in waits) / n

    n0, had0, stops0 = rates(since - days * 86400, since)
    n1, had1, stops1 = rates(since, float("inf"))
    day = time.strftime("%d %B", time.localtime(since)).lstrip("0")
    if n0 < 200:
        return ""
    if n1 < 200:
        return f"Your CLAUDE.md asks agents to keep {name} out of longer commands since {day}. Too early to say whether it helps: {n1} commands so far, 200 needed."
    return (f"Since {day} your CLAUDE.md asks agents to keep {name} out of longer commands. Commands with {name}: {had0:.1f}% in the week before, {had1:.1f}% since. "
            f"Stops for a permission, per 1,000 commands: {stops0:.0f} before, {stops1:.0f} since.")


def _command(call: dict) -> str:
    given = call.get("input")
    return str(given.get("command") or "") if isinstance(given, dict) else ""


def _held_by(held: list[str], every: list[str], asked: dict | None = None) -> str:
    """The one thing that stands out most in the commands that waited, if anything clearly does."""
    best = None
    for name, has, advice in HOLDS:
        if name in (asked or {}):
            continue
        inside = lambda c, has=has: has(c) and len(parts_of(c)) > 1  # noqa: E731  # alone, it already is what the sentence asks for
        k, n_all = sum(map(inside, held)), sum(map(inside, every))
        rest, rest_all = len(held) - k, len(every) - n_all
        if k < 5 or k * 3 < len(held) or not n_all or not rest_all:
            continue
        often = (k / n_all) / max(rest / rest_all, 1 / rest_all)
        if often >= 4 and (best is None or k > best[0]):
            best = (k, n_all, name, advice)
    if best is None:
        return ""
    k, n_all, name, advice = best
    return (f"{k} of them had {name} inside a longer command, although only {max(1, round(100 * n_all / len(every)))}% of all commands do. "
            f"This may help, in your CLAUDE.md. It allows nothing new:\n  {advice}")


def awake(run=subprocess.run) -> str:
    """Whether this Mac will stay awake, in its own words. "" on other systems, or when it does not say."""
    if sys.platform != "darwin":
        return ""
    try:
        sleeps = run(["pmset", "-g"], capture_output=True, text=True, timeout=10).stdout
        power = run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"(?m)^\s*sleep\s+(\d+)(?:\s+\(sleep prevented by ([^)]*)\))?", sleeps)
    if not m:
        return ""
    by = [w.strip() for w in (m[2] or "").split(",") if w.strip() not in ("", "powerd")]  # powerd only holds it while the screen is on
    out = []
    if "'Battery Power'" in power:
        left = re.search(r"(\d+)%", power)
        out.append("This Mac runs on battery" + (f" ({left[1]}%)" if left else "") + ": plug it in.")
    if m[1] != "0" and not by:
        out.append(f"This Mac falls asleep after {m[1]} minute{'s' if m[1] != '1' else ''} without use, and every agent stops with it.")
    elif m[1] != "0":
        out.append(f"This Mac stays awake only while an app keeps it awake{' (now Claude does)' if 'Claude' in by else ''}. Once your agents stop, it may sleep.")
    out.append("Leave the lid open: closing it usually puts the Mac to sleep.")
    return "\n".join(out)


def stopped_before(s: Session, now: float, days: float = 7) -> tuple[int, float]:
    """How often sessions in this folder stood still for a permission lately, and for how long in all."""
    waits, _commands, _hooks = _waits(sorted(Path(s.path).parent.glob("*.jsonl")), now - days * 86400, now)
    return len(waits), sum(t for _at, t, _c in waits)


def leave(sessions: list[Session], state: dict, now: float, mac: str = "") -> str:
    """Before you walk away: what will stand still until you are back, and what may."""
    need = needs_you(sessions, state.get("seen"), state.get("done"))
    busy = still_working(sessions)
    number = {s.id: i for i, s in enumerate(need + busy, 1)}
    asks, over, halfway = ([s for s in need if s.kind == kind] for kind in ("asks", "finished", "stopped"))
    out = []
    if asks:
        out.append(f"{len(asks)} will do nothing until you answer:")
        out += [f"{number[s.id]:>2}  {_name(s)}  ·  {s.text}" + ("  (a background job of its own still runs)" if s.extra.get("jobs") else "") for s in asks]
    if halfway:
        out += ["", f"{len(halfway)} stopped halfway and will not go on by {'itself' if len(halfway) == 1 else 'themselves'}:"]
        out += [f"{number[s.id]:>2}  {_name(s)}  ·  {ago(now - s.since)}" + (" ago" if now - s.since >= 60 else "") + f": {s.text}" for s in halfway]
    if over:
        out += ["", f"{len(over)} finished and will wait for new work:"]
        out += [f"{number[s.id]:>2}  {_name(s)}  ·  {ago(now - s.since)}" + (" ago" if now - s.since >= 60 else "") + (", and the last tests FAILED" if s.tests == "failed" else "") for s in over]
    if busy:
        out += ["", f"{len(busy)} still working:"]
        for s in busy:
            times, lost = stopped_before(s, now) if s.tool != "Codex" else (0, 0.0)
            out.append(f"{number[s.id]:>2}  {_name(s)}" + (f"  ·  may stop: in this folder agents waited for a permission {times} time{'s' if times != 1 else ''} in the last 7 days, {_span(lost)} in all" if times else ""))
    if not out:
        out = ["Nothing is running and nothing needs you."]
    if mac:
        out += ["", mac]
    if asks or busy:
        out += ["", "When you are back: aimpg now away"]
    return "\n".join(out).strip("\n")


def last_break(typed_at: list[float], now: float, least: float = 3600) -> tuple[float, float] | None:
    """The last time you typed nothing anywhere for at least an hour: from your last message until you came back, or now."""
    times = sorted(typed_at) + [now]
    return next(((a, b) for a, b in reversed(list(zip(times, times[1:]))) if b - a >= least), None)


def away(sessions: list[Session], state: dict, now: float) -> str:
    """What every session did while you were gone."""
    gap = last_break(state.get("typed") or [], now)
    if gap is None:
        return "You have not been away for an hour lately."
    start, end = gap
    parts, commits, pulls, still = [], 0, 0, 0.0
    for s in sorted(sessions, key=lambda s: (s.where, s.started)):
        got: dict = {"files": [], "commits": [], "pulls": [], "tests": "", "sent": {}}
        held: list[tuple[float, dict]] = []
        since = ""
        when = lambda r: logs.parse_ts(r.get("timestamp")) or 0.0  # noqa: E731
        every = tail(Path(s.path), lambda r: 0 < when(r) <= start, LATE)
        if s.tool == "Codex":
            every = codex_steps(every, by_end=True)
        rows = [r for r in every if r.get("type") in ("user", "assistant") and start < when(r) <= end]
        held = [(min(b, end) - max(a, start), call) for a, b, call in stalls(every, now) if b > start and a < end and (not call.get("open") or s.extra.get("permission"))]
        if not rows and not held and not (s.tool == "Codex" and start < s.since <= end):
            continue
        work_done(rows, got)
        if got["tests"] == "failed":  # old news if they have passed since you came back
            later: dict = {"files": [], "commits": [], "pulls": [], "tests": "", "sent": {}}
            work_done([r for r in every if r.get("type") in ("user", "assistant") and when(r) > end], later)
            since = ", but they have passed since" if later["tests"] == "passed" else ""
        still += sum(t for t, _call in held)
        commits, pulls = commits + len(got["commits"]), pulls + len(got["pulls"])
        lines = []
        named = [clean(c, 100) for c in got["commits"] if c]
        if got["commits"]:
            lines.append(f"{len(got['commits'])} commit{'s' if len(got['commits']) != 1 else ''}" + (":" if named else ""))
            lines += [f"  {c}" for c in named[-6:]] + ([f"  and {len(named) - 6} earlier"] if len(named) > 6 else [])
        lines += pushed(got)
        lines += [f"opened {u}" for u in got["pulls"]]
        if got["sent"]:
            lines.append(sent_out(got["sent"]))
        if got["files"]:
            lines.append(f"{len(got['files'])} file{'s' if len(got['files']) != 1 else ''} changed")
        if got["tests"]:
            lines.append({"passed": "the last tests passed", "failed": "the last tests FAILED", "unclear": "tests ran, result unclear"}[got["tests"]] + since)
        if held:
            longest = max(held, key=lambda h: h[0])
            lines.append(f"stood still {_span(sum(t for t, _call in held))} waiting for you" + (f", {len(held)} times" if len(held) > 1 else "") + ("; the longest: " if len(held) > 1 else ": ") + _permission(longest[1]).removeprefix("Wants your permission: "))
        lines.append({"asks": "asks you: ", "finished": "finished: ", "stopped": "stopped: ", "working": "still working"}[s.kind] + ("" if s.kind == "working" else s.text))
        parts.append("\n".join(["", _name(s), *(f"  {line}" for line in lines)]))
    clock = lambda t: time.strftime("%H:%M", time.localtime(t))  # noqa: E731
    minutes = round((end - start) / 60)
    head = f"You were away {minutes // 60} h {minutes % 60} min, {clock(start)} to {clock(end) if end < now else 'now'}."
    if not parts:
        return head + " No session did anything."
    asks = sum(s.kind == "asks" for s in needs_you(sessions, state.get("seen"), state.get("done")))
    total = [f"{len(parts)} session{'s' if len(parts) != 1 else ''} worked"] + [f"{n} {w}{'s' if n != 1 else ''}" for n, w in ((commits, "commit"), (pulls, "pull request")) if n] + ([f"{_span(still)} lost to permission questions" + (", added up" if len(parts) > 1 else "")] if still >= 300 else [])
    return "\n".join([head, ", ".join(total) + (f". {asks} ask{'s' if asks == 1 else ''} you something: aimpg now" if asks else "."), *parts])


def recall(s: Session) -> dict:
    """What it takes to pick a session up again, straight from its file: what you asked, what was done since, how it ended."""
    codex = s.tool == "Codex"

    def words(r: dict) -> tuple[str, str]:
        if codex:
            return _codex_words(r)
        if typed(r) is not None:
            return "user", typed(r) or ""
        if r.get("type") != "assistant" or r.get("isSidechain"):
            return "", ""
        blocks = (r.get("message") or {}).get("content")
        return "assistant", "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text") if isinstance(blocks, list) else ""

    # back to the message before your last one, so a bare "yes" can be shown with its question
    rows = tail(Path(s.path), lambda r: words(r)[0] == "user", 2)
    at = max((i for i, r in enumerate(rows) if words(r)[0] == "user"), default=0)
    before = next((w for who, w in map(words, reversed(rows[:at])) if who == "assistant" and w.strip()), "")
    got: dict = {"asked": words(rows[at])[1] if rows else "", "answering": question(before) if before else None, "files": [], "commits": [], "pulls": [], "tests": "", "sent": {}, "said": "", "wants": []}
    for r in rows[at + 1:]:
        who, text = words(r)
        if who == "assistant" and text.strip():
            got["said"] = text
    calls: dict[str, dict] = {}
    if codex:
        work_done(codex_steps(rows[at + 1:]), got)
    else:
        calls = work_done(rows[at + 1:], got)
    if s.extra.get("permission"):
        got["wants"] = [calls[i] for i in s.extra["permission"] if i in calls]
    return got


def repo_of(path: str) -> str | None:
    """The project folder a file or folder is in: the nearest one above it with a .git."""
    at = Path(path)
    try:
        return next((str(d) for d in (at, *at.parents) if (d / ".git").exists()), None) if at.is_absolute() else None
    except (OSError, ValueError):
        return None


def _git(where: str, *args: str, run=subprocess.run) -> str | None:
    """Reads only: takes no lock, starts no helper and fetches nothing."""
    try:
        r = run(["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false", "-C", where, *args],
                capture_output=True, text=True, timeout=10, env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _plain(top: str, run=subprocess.run) -> bool:
    """Whether git only reads here. A project's own settings can name programs that `git status` runs, or a place to fetch from."""
    said = _git(top, "config", "--includes", "--show-scope", "--name-only", "--list", run=run)
    return said is not None and not re.search(r"(?mi)^(?:local|worktree)\s+(?:filter\..*\.(?:clean|process)|remote\..*\.promisor|extensions\.partialclone)$", said)


def uncommitted(files: list[str], run=subprocess.run) -> int | None:
    """How many of these files git has not committed, each asked in its own project; None when that cannot be told."""
    by: dict[str, list[str]] = {}
    for f in files:
        if top := repo_of(str(Path(f).parent)):
            by.setdefault(top, []).append(f)
    said = [_git(top, "status", "--porcelain", "-z", "--no-renames", "--ignore-submodules=all", "--untracked-files=all", "--", *some, run=run) if _plain(top, run) else None for top, some in by.items()]
    return sum(1 for one in said if one for part in one.split("\0") if part) if any(one is not None for one in said) else None


def pushed(got: dict, run=subprocess.run) -> list[str]:
    """Is it pushed? For each project this work was committed in: the commits that no remote has, as far as this computer knows."""
    out = []
    for top in dict.fromkeys(filter(None, (repo_of(d) for d in got.get("in") or [] if os.path.isdir(d)))):
        if not _plain(top, run):
            continue
        name = clean(Path(top).name, 60)
        here, every = ((_git(top, "rev-list", "--count", *what, "--not", "--remotes", "--", run=run) or "").strip() for what in (["HEAD"], [f"--since={int(got.get('first') or 0) - 60}", "HEAD", "--branches"]))
        remote = _git(top, "remote", run=run)
        if not (here.isdigit() and every.isdigit()) or remote is None or (not remote and "push" in (got.get("sent") or {})):
            continue  # it was pushed to an address and not to a remote: nobody here knows what is there
        if int(here):
            out.append(f"{here} commit{'s' if here != '1' else ''} in {name} {'is' if here == '1' else 'are'} only on this computer" + (", not pushed" if remote else ": the project has no remote"))
        elif int(every):
            out.append(f"{every} commit{'s' if every != '1' else ''} in {name}, on another branch, {'is' if every == '1' else 'are'} only on this computer, not pushed")
        else:
            out.append(f"everything committed in {name} is pushed")
    return out


def _lines(text: str, most: int, width: int = 400) -> list[str]:
    lines = [c for c in (clean(line, width) for line in re.sub(r"(?m)(?<=\S)[ ]*\|[ ]*(?=\S)", " · ", re.sub(r"(?s)```.*?```", " ", text)).splitlines()) if c and not re.fullmatch(r"[-:· ]+", c)]
    return lines[:most] + (["…"] if len(lines) > most else [])


def catch_up(s: Session, now: float, run=subprocess.run) -> str:
    """One session on one screen, so you can answer it without scrolling back through it."""
    got = recall(s)
    words = {"asks": "asks you", "stopped": "stopped", "finished": "finished", "working": "still working, last active"}
    out = [f"{_name(s)}  ·  {words[s.kind]}{' ' if s.kind == 'working' else ', '}{ago(now - s.since)}" + (" ago" if now - s.since >= 60 else "")]
    if s.where:
        out.append(exact(s.where)[:300])
    when = f", {ago(now - s.started)} ago" if s.started and now - s.started >= 60 else ""
    if task := re.match(r'<scheduled-task name="([^"]+)"', got["asked"]):
        out += ["", f"Started by your scheduled task {clean(task[1], 80)}{when}"]
    else:
        out += ["", "You said" + when, *(f"  {line}" for line in _lines(got["asked"], 4))]
    if got["answering"] and len(got["asked"]) < 80:
        out.append(f"  (it had asked: {got['answering']})")
    did = []
    if got["files"]:
        def short(f: str) -> str:
            inside = s.where and f.startswith(s.where.rstrip("/") + "/")
            return exact(f[len(s.where.rstrip("/")) + 1:] if inside else f.replace(str(Path.home()), "~", 1))[:160]

        names, n = [short(str(f)) for f in got["files"]], len(got["files"])
        did.append(f"{n} file{'s' if n != 1 else ''} changed: " + ", ".join(names[:6]) + (f" and {n - 6} more" if n > 6 else ""))
        open_ = uncommitted([str(f) for f in got["files"]], run)
        if open_:
            did.append(f"{open_} of them not committed yet")
    if s.tests or got["tests"]:
        did.append(TESTS_SAY[s.tests] if s.tests else {"passed": "the last tests passed", "failed": "the last tests FAILED", "unclear": "tests ran, result unclear"}[got["tests"]])
    if got["commits"]:
        named = [clean(c, 90) for c in got["commits"] if c]
        did.append(f"{len(got['commits'])} commit{'s' if len(got['commits']) != 1 else ''}" + (f", the last: {named[-1]}" if named else ""))
    did += pushed(got, run)
    did += [f"opened {u}" for u in got["pulls"]]
    if got["sent"]:
        did.append(sent_out(got["sent"]))
    if did:
        out += ["", "Since then", *(f"  {d}" for d in did)]
    if got["said"].strip():
        out += ["", "It says", *(f"  {line}" for line in _lines(got["said"], 8) if s.kind != "asks" or line != s.text)]
    for call in got["wants"]:
        out += ["", _permission(call), *(f"  {line}" for line in asked_for(call))]
    if s.kind == "asks" and not got["wants"]:
        out += ["", "It asks", f"  {s.text}"]
    return "\n".join(out)


def app_link(session_id: str, root: Path | None = None) -> str | None:
    """The Claude app's own link to a session. The app keeps this in files it does not document, so not finding it is normal."""
    for f in (root or APP_SESSIONS).glob("*/*/local_*.json"):
        try:
            text = f.read_text()
            if session_id in text and json.loads(text).get("cliSessionId") == session_id and re.fullmatch(r"local_[0-9a-f-]{36}", f.stem):
                return f"claude://claude.ai/epitaxy/{f.stem}"
        except (OSError, ValueError, AttributeError):
            continue
    return None


def go(s: Session, run=subprocess.run) -> str:
    """Take the person to a session. One in a terminal is probably still open there, so it is not started a second time."""
    if s.extra.get("app") and sys.platform == "darwin":
        link = app_link(s.id)
        try:
            if link and run(["open", link], capture_output=True, timeout=10).returncode == 0:
                return f"Opened {_name(s)} in the Claude app."
        except (OSError, subprocess.SubprocessError):
            pass
        return f"Open the Claude app and choose {_name(s)}."
    resume = f"codex resume {shlex.quote(s.id)}" if s.tool == "Codex" else f"claude --resume {shlex.quote(s.id)}"
    where = exact(shlex.quote(s.where)) if s.where else ""
    return f"{_name(s)} runs in a terminal. If you closed that window:\n  " + (f"cd {where} && " if where else "") + resume


def next_one(state: dict, sessions: list[Session]) -> tuple[Session | None, int]:
    """The first session that needs you and that `next` has not taken you to since it last changed, and how many such follow it."""
    been = state.get("been") if isinstance(state.get("been"), dict) else {}
    left = [s for s in needs_you(sessions, state.get("seen"), state.get("done")) if been.get(_folder(s.path)) != s.since]  # by file: two projects can hold one session
    return (left[0], len(left) - 1) if left else (None, 0)


def week(state: dict, now: float) -> str:
    """How long finished work waited before you came back to it, this week against the week before."""
    w = state.get("waits") or {}
    day = lambda n: time.strftime("%Y-%m-%d", time.localtime(now - n * 86400))  # noqa: E731
    this, before = ([g for n in span for g in w.get(day(n), [])] for span in (range(0, 7), range(7, 14)))
    if not this:
        return "No finished work waited for you in the last 7 days."
    long = sum(g >= 1800 for g in this)
    out = f"In the last 7 days you came back to finished work {len(this)} times, half of them within {_span(statistics.median(this))}."
    out += f"\n{long} time{'s' if long != 1 else ''} it had waited half an hour or more."
    if len(before) >= 5:
        out += f"\nThe 7 days before: {len(before)} times, half of them within {_span(statistics.median(before))}, {sum(g >= 1800 for g in before)} of half an hour or more."
    return out + "\nWaits over 4 hours are left out: that is sleep or a day off."


def _span(seconds: float) -> str:
    return f"{max(1, round(seconds / 60))} min" if seconds < 5400 else f"{seconds / 3600:.1f} hours"


# ------------------------------------------------------------------ one notification, when it matters

def no_notifier(platform: str = "", which=shutil.which) -> str:
    """Why notifications could never appear on this computer, or "" when they can."""
    platform = platform or sys.platform
    if platform == "darwin" or (platform.startswith("linux") and which("notify-send")):
        return ""
    if platform.startswith("linux"):
        return "Notifications need the program notify-send, and it is not on this computer (Debian and Ubuntu: sudo apt install libnotify-bin). aimpg now itself works without it."
    return "Notifications work on macOS and Linux only. aimpg now itself works without them."


def notify(title: str, text: str, run=subprocess.run) -> bool:
    if sys.platform == "darwin":  # the words go in as arguments, never as script
        argv = ["osascript", "-e", "on run argv", "-e", "display notification (item 1 of argv) with title (item 2 of argv)", "-e", "end run", text, title]
    else:
        argv = ["notify-send", "--", title, text]
    try:
        return run(argv, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ping(transcript: str, wait: float = PING_AFTER, sleep=time.sleep, tell=notify, clock=time.time, asked: bool = False) -> bool:
    """Run when an answer ended: look again after a while, and speak up only if it still needs the person. When it waits for a
    job of its own, keep looking: one that has not come back after STUCK usually does not."""
    sleep(wait)
    try:
        s = claude_session(Path(transcript), clock(), asked)
        if s and s.kind == "working" and s.extra.get("job"):
            since = s.since
            for _ in range(round((STUCK - wait) / 300) + 1):
                sleep(300)
                s = claude_session(Path(transcript), clock())
                if s is None or s.since != since:
                    return False  # it went on, or you did
            if s.kind != "working" or not s.extra.get("job") or clock() - since < STUCK:
                return False
        elif s is None or s.kind == "working" or s.extra.get("cut") or clock() - s.since < wait - 5:
            return False  # already answered, going again, or stopped by you
    except OSError:
        return False
    news = []

    def note(state: dict) -> None:
        told = state.setdefault("told", {})
        if told.get(s.id) != s.since:
            news.append(True)
            told[s.id] = s.since
            for old in list(told)[:-50]:
                del told[old]

    change_state(note)
    if not news:
        return False
    if s.kind == "working":
        return tell(f"{_name(s)} still waits for its own job", clean(f"{s.extra['job']}: {STUCK // 60} min and no result. It may be stuck.", 140))
    return tell(f"{_name(s)} {'asks you' if s.kind == 'asks' else s.kind}", ("The last tests FAILED. " if s.tests == "failed" else "") + clean(s.text, 140))


def untouched(run=subprocess.run) -> float | None:
    """Seconds since anyone touched this Mac's keyboard, mouse or trackpad. None on other systems, or when it does not say."""
    if sys.platform != "darwin":
        return None
    try:
        m = re.search(r'"HIDIdleTime" = (\d+)', run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True, timeout=10).stdout)
    except (OSError, subprocess.SubprocessError):
        return None
    return int(m[1]) / 1e9 if m else None


def welcome_back(idle=untouched, sleep=time.sleep, tell=notify, clock=time.time, most: float = 16 * 3600) -> bool:
    """A notification to an empty desk is gone when you return. So after one of those, wait for the person, and say once what still needs them."""
    still = idle()
    if still is None or still < PING_AFTER - 10:
        return False  # somebody is here, and has just been told
    left = clock() - still
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with STATE.with_name(f".{STATE.name}.back").open("w") as lock:
        try:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, OSError):
            return False  # another session's notification is waiting for you already, and will speak for all of them
        while still >= LOOK_AGAIN + 5:
            if clock() - left > most:
                return False
            sleep(LOOK_AGAIN)
            if (still := idle()) is None:
                return False
        now = clock()
        if now - left < AWAY:
            return False
        state = load_state()
        need = [s for s in needs_you(current(None, now), state.get("seen"), state.get("done")) if s.since >= left and not s.extra.get("cut")]
        if not need:
            return False
        names = [f"{_name(s)} {'asks you' if s.kind == 'asks' else s.kind}" for s in need]
        if len(need) == 1:
            return tell(f"While you were away: {names[0]}", clean(need[0].text, 140))
        return tell(f"While you were away: {len(need)} sessions need you", ", ".join(names[:3]) + (f" and {len(need) - 3} more" if len(need) > 3 else "") + ". In a terminal: aimpg now")


def on_stop(data: dict, spawn=subprocess.Popen) -> int:
    """Claude Code calls this when an answer ends, an error stops it, or it asks for a permission. It must return at once, so the waiting happens in a process of its own."""
    path = data.get("transcript_path")
    if path:
        asked = ["asked"] if data.get("hook_event_name") == "Notification" else []
        spawn([sys.executable, "-m", "aimpg.now", "ping", str(path), *asked], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
              cwd=Path(__file__).resolve().parent.parent)  # python -m looks for modules in the current folder first, and that is somebody's project
    return 0


HOOKS = (("Stop", {}), ("StopFailure", {}), ("Notification", {"matcher": "permission_prompt"}))  # an answer ended, an error ended it, a permission is asked


def _is_ours(hook: dict) -> bool:
    command = str(hook.get("command", ""))
    return "aimpg" in command and command.endswith("hook stop")


def _without_ours(entries: list) -> list:
    """Takes out our command only: an entry may hold somebody else's too."""
    out = []
    for e in entries:
        kept = [h for h in e.get("hooks") or [] if not _is_ours(h)]
        if kept or not e.get("hooks"):
            out.append({**e, "hooks": kept} if len(kept) != len(e.get("hooks") or []) else e)
    return out


def _knows_hook(exe: list[str], run=subprocess.run) -> bool:
    try:
        r = run([*exe, "hook", "--help"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and "stop" in r.stdout


def install(settings: Path | None = None, remove: bool = False, confirm=input, exe=None) -> str:
    """Add or take out our hooks, leaving everything else in Claude Code's settings as it is."""
    from aimpg import live

    settings = settings or live.SETTINGS
    current = live._load_settings(settings) if settings.exists() or not remove else {}
    new = json.loads(json.dumps(current))
    hooks = new["hooks"] = new.get("hooks") or {}
    for event, _only in HOOKS:
        entries = hooks.get(event) or []
        if not isinstance(entries, list) or not all(isinstance(e, dict) and isinstance(e.get("hooks") or [], list) and all(isinstance(h, dict) for h in e.get("hooks") or []) for e in entries):
            raise live.SettingsError(f"{settings} has a {event} hook in a shape aimpg doesn't expect. Nothing changed.")
    if not exe and not remove:
        exe, note = live.launcher()
        if exe is None:
            return note
        if not _knows_hook(exe):  # an older aimpg would answer every hook with an error
            return f"The aimpg at {exe[0]} is too old for this. Run: uv tool upgrade aimpg. Nothing changed."
        if why := no_notifier():  # installed and silent for ever is worse than not installed
            return f"{why} Nothing changed."
        if note:
            print(note)
    for event, only in HOOKS:
        rest = _without_ours(hooks.get(event) or [])
        if not remove:
            rest.append({**only, "hooks": [{"type": "command", "command": f"{live._prefix(exe)} hook stop", "timeout": 10}]})
        if rest:
            hooks[event] = rest
        else:
            hooks.pop(event, None)
    if not hooks:
        new.pop("hooks")
    if new == current or (remove and new == {k: v for k, v in current.items() if k != "hooks" or v}):
        return "Notifications were not installed. Nothing changed." if remove else "Already installed."
    live._check_writable(settings)
    if not remove:
        print(f"This sets three hooks in {settings}: when an answer ends, an error or a limit stops it, or Claude Code asks for a permission, and nobody is back within two minutes, you get a notification.")
        try:
            answer = confirm("Apply? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() != "y":
            return "Nothing changed."
    settings.parent.mkdir(parents=True, exist_ok=True)
    live._write_json(settings, new)
    return "Removed." if remove else "Installed. It starts with your next session. Undo any time: aimpg now uninstall"


def _action(word: str) -> str | int:
    if word in ("next", "open", "done", "leave", "away", "todo", "install", "uninstall"):
        return word
    if word.isdecimal():
        return int(word)
    raise argparse.ArgumentTypeError(f"{word!r} is not a number from the list, next, open, done, leave, away, todo, install or uninstall")


def _hours(word: str) -> float:
    try:
        hours = float(word)
    except ValueError:
        hours = 0.0
    if not hours > 0:  # also "nan", which would quietly find nothing
        raise argparse.ArgumentTypeError(f"{word!r} is not a number of hours above 0")
    return hours


def add_parser(sub) -> None:
    p = sub.add_parser("now", help="which of your AI sessions need you, and what they are asking")
    p.add_argument("action", nargs="?", type=_action, metavar="N | next | open N | done N | leave | away | todo | install | uninstall", help="N: catch up on that session; next: go to the next one that needs you; open N: go to it; done N: clear it from the list; leave: before you walk away, what will stand still without you; away: what every session did while you were gone; todo: the jobs your agents left for you; install or uninstall: notifications in Claude Code")
    p.add_argument("number", nargs="*", type=int, metavar="", help=argparse.SUPPRESS)
    p.add_argument("--hours", type=_hours, help="how far back to look (default: 24, and unanswered questions for 30 days)")
    p.add_argument("--all", action="store_true", help="show every session that needs you")
    p.add_argument("--seen", action="store_true", help="hide what is finished now; open questions stay")
    p.add_argument("--week", action="store_true", help="how long finished work waited for you")
    p.add_argument("--json", action="store_true", help="print the result as JSON")


def main(args) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # a terminal that cannot show a character must not cost you the list
    _UNSAVED.clear()
    numbers, args.number = args.number, args.number[0] if args.number else None
    if args.action in ("open", "done") or isinstance(args.action, int):
        state = load_state()
        s = pick(state, args.action if isinstance(args.action, int) else args.number, look(24 * KEPT), unchanged=args.action == "done")
        if isinstance(s, str):
            print(s, file=sys.stderr)
            return 1
        if isinstance(args.action, int):
            print(catch_up(s, time.time()))
        elif args.action == "open":
            print(go(s))
        elif s.kind == "working":
            print(f"{_name(s)} is still working: there is nothing to clear.", file=sys.stderr)
            return 1
        else:
            change_state(lambda state: state.update(done={**dict(list((state.get("done") or {}).items())[-200:]), s.id: s.since}))
            print(f"Cleared {_name(s)}. It comes back if something new happens there.")
        return 0
    if args.action == "next":
        now, state = time.time(), load_state()
        sessions = current(args.hours, now)
        s, more = next_one(state, sessions)
        if s is None:
            waiting = len(needs_you(sessions, state.get("seen"), state.get("done")))
            keep(lambda fresh: fresh.pop("been", None))  # so that the next call begins again at the first
            print(f"You have been to all that need you; {waiting} still wait{'s' if waiting == 1 else ''} for an answer or a done. Run it again to start over." if waiting else "Nothing needs you.")
            return 0
        print(catch_up(s, now) + "\n\n" + go(s))
        here = {_folder(one.path) for one in sessions}  # a session that left the list needs no remembering
        keep(lambda fresh: fresh.update(shown=[[s.id, s.since]], been={**{k: v for k, v in (fresh["been"] if isinstance(fresh.get("been"), dict) else {}).items() if k in here}, _folder(s.path): s.since}))
        if not _UNSAVED:
            print("\naimpg now done 1  clears this one" + (f"   ·   next  takes you on, {more} more" if more else ""))
        return 0
    if args.action == "away":
        state, now = load_state(), time.time()
        learn(state, now=now)
        keep(keep_habits(state))
        gap = last_break(state["typed"], now)
        print(away(look((now - gap[0]) / 3600 + 1, now) if gap else [], state, now))
        return 0
    if args.action == "todo":
        now, state = time.time(), load_state()
        jobs = jobs_left(now, state.get("ticked"))
        if args.number is None:
            keep(lambda fresh: (fresh.pop("listed", None), fresh.update(looked_at=now, seen_jobs=[_job_key(*one) for one in jobs])))
            print(todo(jobs, now, args.all))
            return 0
        listed = _keys(state.get("seen_jobs"), 3)  # the numbers you saw, also when an agent has written something since
        if not all(0 < k <= len(listed) for k in numbers):
            print("There is no job with that number. Run aimpg now todo first.", file=sys.stderr)
            return 1
        picked = [listed[k - 1] for k in dict.fromkeys(numbers)]
        change_state(lambda fresh: fresh.update(ticked=[*_keys(fresh.get("ticked"), 4), *([now, *key] for key in picked)][-500:]))
        for key in picked:
            job = next((one[2] for one in jobs if _job_key(*one) == key), None)
            print(f"Ticked off: {job}" if job else "That one was ticked off already.")
        return 0
    if args.action and args.action != "leave":
        from aimpg.live import SettingsError

        try:
            print(install(remove=args.action == "uninstall"))
        except SettingsError as e:
            print(f"aimpg now: {e}", file=sys.stderr)
            return 1
        return 0
    now = time.time()
    state = load_state()
    if not state.get("files") and not args.json:
        print("Learning your habits from past sessions, once…", file=sys.stderr)
    sessions = current(args.hours, now)
    learn(state, now=now)
    learned = state
    state = keep(lambda fresh: (keep_habits(learned)(fresh), note_rules(fresh, now)))
    if args.seen:
        state["seen"] = {s.id: s.since for s in sessions if s.kind in ("finished", "stopped")}
    need = needs_you(sessions, state.get("seen"), state.get("done"))
    if args.action == "leave":
        keep(lambda fresh: fresh.update(shown=[[s.id, s.since] for s in need + still_working(sessions)]))
        print(leave(sessions, state, now, awake()))
        return 0
    if not args.week:
        state["shown"] = [[s.id, s.since] for s in need + still_working(sessions)]
        keep(lambda fresh: fresh.update({k: state[k] for k in ("shown", "seen") if k in state}))
    if not sessions and not args.json and not args.week and not any_session():
        print(f"No Claude Code or Codex sessions on this computer yet. Looked in {logs.DEFAULT_ROOT} and {codex_logs.DEFAULT_ROOT}.")
        return 0
    if args.json:
        print(json.dumps({"needs_you": [s.__dict__ for s in need], "working": [s.__dict__ for s in sessions if s.kind == "working"]}, indent=2))
    else:
        print("\n".join(filter(None, (week(state, now), nudges(now, asked=state.get("asked")), stood_still(now, asked=state.get("asked"))))) if args.week else "\n\n".join(filter(None, (render(sessions, state, now, args.all), jobs_line(state, now)))))
    return 0


if __name__ == "__main__":  # started by on_stop
    if sys.argv[1:2] == ["ping"] and len(sys.argv) in (3, 4):
        if ping(sys.argv[2], asked=sys.argv[3:] == ["asked"]):
            welcome_back()
