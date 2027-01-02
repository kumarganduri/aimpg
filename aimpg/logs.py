"""Tolerant parser for Claude Code session logs (~/.claude/projects/**/*.jsonl).

The log format is not a public API, so nothing here is fatal: every row we
can't use is counted in `ParseResult.stats` and surfaced by the receipt's
coverage line instead of being dropped silently.

Two facts about the format drive the design (measured on real logs):

* Claude Code writes one row per content block and repeats the request's
  `usage` on each, so summing rows overcounts ~2.5x. We dedupe by
  `requestId` and keep the row with the largest `output_tokens` (partial
  streaming rows can carry smaller counts).
* Logs are filed under the folder a session *started* in, which is often
  not the repo it worked on. Every row carries its own `cwd`; we use that
  and never the log folder name.
"""

from __future__ import annotations

import bisect
import json
import os
import re
import shlex
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

from aimpg.model import CommitCall, ParseResult, Request, Usage

DEFAULT_ROOT = Path.home() / ".claude" / "projects"

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SYNTHETIC_MODEL = "<synthetic>"

# `git commit` as a command, not text inside a pipe like `git log | grep commit`.
_GIT_COMMIT = re.compile(r"\bgit\b[^|;&\n]{0,200}?\bcommit\b")  # bounded: long one-line commands stay fast


# What an agent's closing message says about the work, read by its wording. English only, and
# deliberately narrow, because real closing messages are long and cover more than the commit:
# "not_done" needs the agent to say outright that the work is unfinished, failing or unverified
# (not that something else is blocked, or that it needs the user's go-ahead), and a sentence that
# clause that starts with "if", "when", "once" or "until" is a condition, not a statement. Checked against a few
# hundred real closing messages; still a rough reading. Only the class is stored, never the text.
_SAID_NOT_DONE = re.compile(
    r"\b(?:not (?:yet )?(?:done|finished|complete|completed|fixed|implemented|verified|tested)"
    r"|only partly|partially (?:done|implemented|fixed|working)|work in progress"
    r"|still (?:fails|failing|broken|doesn't work|does not work)"
    r"|(?:tests?|checks?|builds?|suite) (?:is |are )?(?:still )?(?:fails|failing|broken|red)"
    r"|\d+ (?:tests? )?(?:failing|failures?|failed)\b(?! before)"
    r"|(?:does|do)(?:n't| not) (?:pass|work|compile|build) yet"
    r"|(?:could|can)(?:n't| not|not) (?:run|verify|test|reproduce|confirm) (?:it|this|that|the|them|any|my|whether)"
    r"|(?:was|were)(?:n't| not) able to (?:run|verify|test|finish|complete|reproduce|confirm)"
    r"|unable to (?:run|verify|test|finish|complete|reproduce|confirm)"
    r"|untested|unverified|haven't (?:run|tested|verified)|have not (?:run|tested|verified)"
    r"|didn't (?:run|test|verify) (?:it|this|that|the|them|any)|did not (?:run|test|verify) (?:it|this|that|the|them|any)"
    r"|remaining (?:work|failure|failures)|not working yet)\b", re.I)
_SAID_DONE = re.compile(
    r"\b(?:done|finished|completed?|fixed|implemented|resolved|solved|working now|works now"
    r"|(?:all |the )?(?:tests?|checks?|suite) (?:now )?(?:pass|passes|passed|passing|are green|is green)"
    r"|\d+ (?:tests? )?pass(?:ed|ing)?|successfully)\b|✅", re.I)
# "If CI fails, nothing is tagged" and "I'll report when it's done" state nothing about the work as it is
_CONDITION = re.compile(r"\b(?:if|when|once|until|unless|whether|in case|as soon as|after)\b[^.!?;\n]*", re.I)
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)  # quoted code and names are not the agent's own statement
_LEAD = 600  # a closing message leads with its bottom line; later paragraphs are about other things


def _statements(text: str) -> str:
    """The text without quoted code and without its conditional clauses."""
    return _CONDITION.sub(" ", _CODE.sub(" ", text))


def said_of(text: str) -> str:
    """"done" | "not_done" | "none": what a closing message says about the work it just committed."""
    if not text or not text.strip():
        return "none"
    text = _statements(text.strip())
    if _SAID_NOT_DONE.search(text):
        return "not_done"
    return "done" if _SAID_DONE.search(text[:_LEAD]) else "none"


def parse_ts(value: str | None) -> float | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def iter_log_files(root: Path | None = None) -> Iterator[Path]:
    root = root or DEFAULT_ROOT  # looked up at call time so tests can point it elsewhere
    if not root.is_dir():
        return
    # rglob also matches directories and dangling symlinks named *.jsonl
    yield from sorted(p for p in root.rglob("*.jsonl") if p.is_file())


_HERE = re.compile(r"(?<!<)<<-?\s*(['\"]?)(\w+)\1")  # text handed to a program follows, not commands
_MESSAGE = re.compile(r"\$\(cat$|\bcommit\b[^\n;|&]*\s(?:-\w*F\s*|--file[= ])-$")


def without_here(command: str, titles: bool = False) -> str:
    """A command without its here-documents. `titles` keeps the ones inside $(cat <<…) and after `commit -F -`, which is how commit messages are written."""
    lines = command.split("\n")
    ends: dict[str, list[int]] = {}
    for i, line in enumerate(lines):
        ends.setdefault(line.strip(), []).append(i)
    out, i = [], 0
    while i < len(lines):
        m = _HERE.search(lines[i])
        after = [] if m is None else ends.get(m[2], [])
        k = bisect.bisect_right(after, i)
        if m is None or k == len(after) or (titles and _MESSAGE.search(lines[i][: m.start()].rstrip())):
            out.append(lines[i])
            i += 1
        else:
            out.append(lines[i][: m.start()] + lines[i][m.end():])
            i = after[k] + 1
    return "\n".join(out)


def commit_cwds(command: str, row_cwd: str) -> list[str]:
    """The folder each `git commit` of a command runs in.

    Follows `cd`, `pushd` and `popd` before it, on the same line or an earlier one, and `git -C <dir> commit`. A `cd` inside ( ) ends there,
    and text handed to another program (a here-document) is not a command."""
    out: list[str] = []
    cwd, groups, pushed = row_cwd, [], []
    for segment in re.split(r"&&|;|\|\||\n", without_here(command)):
        part = segment.strip()
        while part[:1] in ("(", "{"):
            if part[0] == "(":
                groups.append(cwd)
            part = part[1:].lstrip()
        if go := re.match(r"(cd|pushd)\s+(.+?)[\s)]*$", part):
            if go[1] == "pushd":
                pushed.append(cwd)
            cwd = _resolve(go[2], cwd)
        elif re.match(r"popd\b", part) and pushed:
            cwd = pushed.pop()
        elif _GIT_COMMIT.search(segment):
            try:
                tokens = shlex.split(segment)
            except ValueError:
                tokens = segment.split()
            i = tokens.index("-C") if "-C" in tokens else len(tokens)
            out.append(_resolve(tokens[i + 1], cwd) if i + 1 < len(tokens) else cwd)
        for _ in range(part.count(")") - part.count("(")):
            if groups:
                cwd = groups.pop()
    return out


def commit_cwd(command: str, row_cwd: str) -> str | None:
    """Repo dir the first `git commit` of a command runs in, or None if it isn't one."""
    return next(iter(commit_cwds(command, row_cwd)), None)


_REDIRECT = re.compile(r"(?<![0-9&>])>>?\s*([^\s|;&<>()]+)")
_FILE_COMMANDS = {"mv", "cp", "rm", "touch", "tee"}
_PATH_COMMANDS = _FILE_COMMANDS | {"sed", "perl"}


def bash_paths(command: str) -> set[str]:
    """Files a shell command writes or moves, as written (not resolved).

    Covers `sed -i`, `perl -pi/-i`, `>`/`>>` redirects, and mv/cp/rm/touch/tee.
    Best effort: anything missed falls through to "unattributed", never to a
    wrong commit.
    """
    found: set[str] = set()
    for target in _REDIRECT.findall(command):
        if not target.startswith(("/dev/", "&")):
            found.add(target.strip("'\""))
    for segment in re.split(r"&&|\|\||;|\|", command):
        first = segment.split(None, 1)[0] if segment.strip() else ""
        if os.path.basename(first.strip("'\"")) not in _PATH_COMMANDS:
            continue  # full shell tokenizing is slow; only do it for commands we read
        try:
            tokens = shlex.split(segment)
        except ValueError:
            continue
        # drop redirect tokens so their targets aren't read as arguments
        tokens = [t for t in tokens if not re.match(r"^\d*>>?", t)]
        if not tokens:
            continue
        cmd, args = os.path.basename(tokens[0]), tokens[1:]
        if cmd == "sed" and any(a == "-i" or a.startswith("-i") for a in args):
            found.update(_sed_files(args))
        elif cmd == "perl" and any(a.startswith("-") and "i" in a for a in args):
            found.update(_after_script(args))
        elif cmd in _FILE_COMMANDS:
            found.update(a for a in args if not a.startswith("-"))
    return {p for p in found if p and not p.startswith("$")}


def _sed_files(args: list[str]) -> list[str]:
    script_given = any(a in ("-e", "--expression") or a.startswith("-e") for a in args)
    files, skip_next, seen_script = [], False, script_given
    for k, a in enumerate(args):
        if skip_next:
            skip_next = False
            continue
        if a in ("-e", "--expression", "-f"):
            skip_next = True
            continue
        if a == "-i" and k + 1 < len(args) and (args[k + 1] == "" or args[k + 1].startswith(".")):
            skip_next = True  # BSD/macOS: `-i ''` or `-i .bak` takes a backup suffix
            continue
        if a.startswith("-"):
            continue
        if not seen_script:
            seen_script = True  # first positional is the sed script
            continue
        files.append(a)
    return files


def _after_script(args: list[str]) -> list[str]:
    files, skip_next = [], False
    for a in args:
        if skip_next:
            skip_next = False
            continue
        if a.startswith("-"):
            skip_next = a.endswith("e")  # -e / -pe / -pie take the script next
            continue
        files.append(a)
    return files


def _resolve(path: str, base: str) -> str:
    path = path.strip().strip("'\"")
    path = os.path.expanduser(path)
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(base, path))


def _usage(raw: object) -> Usage | None:
    if not isinstance(raw, dict):
        return None
    try:
        values = [
            int(raw.get(k) or 0)
            for k in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
                "output_tokens",
            )
        ]
        split = raw.get("cache_creation") if isinstance(raw.get("cache_creation"), dict) else {}
        one_hour = int(split.get("ephemeral_1h_input_tokens") or 0)
        # Thinking is generated text: it costs decode energy and is billed as output,
        # but Claude Code logs it outside output_tokens (verified against logged
        # session costs: 58/60 per-model totals match only when it's added).
        details = raw.get("output_tokens_details") if isinstance(raw.get("output_tokens_details"), dict) else {}
        values[3] += int(details.get("thinking_tokens") or 0)
    except (TypeError, ValueError, OverflowError):  # OverflowError: Infinity / 1e400
        return None
    if any(v < 0 for v in values) or one_hour < 0:
        return None
    return Usage(*values, cache_write_1h=min(one_hour, values[1]))


_TOOL_USE_ID = re.compile(rb'"tool_use_id":\s*"([^"]+)"')


def _worth_parsing(line: bytes, pending_commits: dict[str, CommitCall], closing: dict | None = None) -> bool:
    """Cheap byte check so we only JSON-decode rows that can matter.

    Most bytes in a log are tool results (file contents, command output) we
    never use. A row can only carry usage if it contains `"usage"`, and only
    issue tool calls if it contains `"tool_use"`; a tool result matters only
    when it closes a `git commit` call we're timing.
    """
    if b'"usage"' in line or b'"tool_use"' in line:
        return True
    if closing:  # a commit is waiting for the agent's closing message: every row until the user speaks again
        return True
    if b'"tool_result"' in line:
        return any(m.decode(errors="replace") in pending_commits for m in _TOOL_USE_ID.findall(line))
    return False


def parse_logs(files: Iterable[Path]) -> ParseResult:
    stats: Counter[str] = Counter()
    versions: Counter[str] = Counter()
    best: dict[str, Request] = {}
    pending_commits: dict[str, CommitCall] = {}
    files_touched: dict[str, set[tuple[str, str]]] = {}
    closing: dict[str, str] = {}  # session -> the commit call whose closing message is still being written
    closing_text: dict[str, str] = {}  # commit call -> what the agent wrote after it, until the user spoke

    for path in files:
        closing.clear()  # a session's rows are in one file; nothing carries over to the next
        stats["files"] += 1
        try:
            fh = open(path, "rb")
        except OSError:  # deleted since it was listed, permission denied, ...
            stats["unreadable_files"] += 1
            continue
        with fh:
            for line in fh:
                if not line.strip():
                    continue
                stats["rows"] += 1
                if not line.rstrip().endswith(b"}"):  # cut off mid-write: would slip past the cheap filter below
                    stats["corrupt_rows"] += 1
                    continue
                if not _worth_parsing(line, pending_commits, closing):
                    continue
                try:
                    row = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    stats["corrupt_rows"] += 1
                    continue
                if not isinstance(row, dict):
                    stats["corrupt_rows"] += 1
                    continue
                if row.get("version"):
                    versions[str(row["version"])] += 1
                _handle_row(row, stats, best, pending_commits, files_touched, closing, closing_text)

    for call_id, text in closing_text.items():
        call = pending_commits.get(call_id)
        if call is not None:
            pending_commits[call_id] = CommitCall(call.session_id, call.cwd, call.start, call.end, said_of(text))

    result = ParseResult(
        requests=sorted(best.values(), key=lambda r: r.ts),
        commit_calls=sorted(pending_commits.values(), key=lambda c: c.start),
        files_touched=files_touched,
        versions=dict(versions),
    )
    stats["unique_requests"] = len(best)
    result.stats = dict(stats)
    return result


def _handle_row(
    row: dict,
    stats: Counter[str],
    best: dict[str, Request],
    pending_commits: dict[str, CommitCall],
    files_touched: dict[str, set[tuple[str, str]]],
    closing: dict[str, str] | None = None,
    closing_text: dict[str, str] | None = None,
) -> None:
    message = row.get("message")
    if not isinstance(message, dict) or row.get("type") not in ("user", "assistant"):
        return  # other records repeat messages that are in the file already, without their time or folder
    session = str(row.get("sessionId") or "")
    cwd = str(row.get("cwd") or "")
    ts = parse_ts(row.get("timestamp"))
    closing = closing if closing is not None else {}
    closing_text = closing_text if closing_text is not None else {}
    main = not row.get("isSidechain")  # a sub-agent's words are not the agent's closing message

    content = message.get("content")
    if main and row.get("type") == "user" and not row.get("isMeta") and session in closing:
        # the user speaks again (not a tool result): the agent's closing message for that commit is over
        if isinstance(content, str) or (isinstance(content, list) and any(
                isinstance(b, dict) and b.get("type") == "text" for b in content)):
            del closing[session]
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text" and main and row.get("type") == "assistant" and session in closing:
                call_id, text = closing[session], str(block.get("text") or "")
                if text and not closing_text.get(call_id, "").endswith(text):  # a row written twice is read once
                    closing_text[call_id] = (closing_text.get(call_id, "") + "\n" + text)[-4000:]
            elif kind == "tool_use":
                _tool_use(block, session, cwd, ts, pending_commits, files_touched)
                if main and block.get("name") == "Bash" and str(block.get("id")) in pending_commits:
                    closing[session] = str(block["id"])  # a commit call: what the agent writes from here on is about it
                    closing_text.setdefault(str(block["id"]), "")
            elif kind == "tool_result":
                call = pending_commits.get(str(block.get("tool_use_id")))
                if call is not None and ts is not None and call.end is None:
                    pending_commits[str(block.get("tool_use_id"))] = CommitCall(
                        call.session_id, call.cwd, call.start, ts, call.said
                    )

    if row.get("type") != "assistant" or "usage" not in message:
        return
    stats["usage_rows"] += 1
    model = str(message.get("model") or "")
    if model == SYNTHETIC_MODEL:
        stats["skipped_synthetic"] += 1
        return
    usage = _usage(message.get("usage"))
    key = row.get("requestId") or (
        f"{session}:{message['id']}" if session and message.get("id") else None
    )
    if usage is None or ts is None or not key:
        stats["skipped_requests"] += 1
        stats["skipped_bad_shape"] += 1
        return
    request = Request(
        id=str(key),
        session_id=session,
        model=model,
        ts=ts,
        usage=usage,
        cwd=cwd,
        is_sidechain=bool(row.get("isSidechain")),
    )
    current = best.get(request.id)
    if current is None:
        best[request.id] = request
    else:
        stats["duplicate_rows"] += 1
        if usage.output > current.usage.output:
            best[request.id] = request


def _tool_use(
    block: dict,
    session: str,
    cwd: str,
    ts: float | None,
    pending_commits: dict[str, CommitCall],
    files_touched: dict[str, set[tuple[str, str]]],
) -> None:
    name = block.get("name")
    args = block.get("input") if isinstance(block.get("input"), dict) else {}
    if name == "Bash":
        command = str(args.get("command") or "")
        repo_dir = commit_cwd(command, cwd)
        if repo_dir and ts is not None and block.get("id"):
            pending_commits[str(block["id"])] = CommitCall(session, repo_dir, ts, None)
        for target in bash_paths(command):
            files_touched.setdefault(session, set()).add((cwd, target))
    elif name in EDIT_TOOLS:
        target = args.get("file_path") or args.get("notebook_path")
        if target:
            files_touched.setdefault(session, set()).add((cwd, str(target)))
