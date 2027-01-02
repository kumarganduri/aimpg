"""aimpg: miles per gallon for AI coding. It reads what is on your machine; nothing is uploaded unless a command says so.

  your AI usage (reads the Claude Code, Codex or Cursor usage on this machine)
    now       which of your AI sessions need you, and what they are asking
    report    what your AI coding cost, how much of it lasted, and what would have saved the most
    price     what each file and function cost to write, and what the code you threw away cost
    limits    how much work 1% of your Codex or Claude plan limit buys, and whether that changed
    live      a status line and a cost note after each commit, inside Claude Code (install / uninstall)

  any git repo (reads git history only)
    repo      do commits labelled as AI-written last as long as the rest?
    where     which folders have AI-labelled commits reworked most, and which commits lost the most?
    rules     did changing CLAUDE.md / AGENTS.md change how long AI-labelled commits last?
    credits   how many commits say AI helped, and did a rule change alter that?
    year      your year of coding with AI, with a card to share

  test a setup on your own past commits (paid runs ask first)
    replay    compare models and agent setups; start with: replay select .
    verify    check an efficiency claim
    defaults  turn that evidence into the repo's default Claude Code model
    submit    share a verify record on the public scoreboard

  teams and reports
    pr        AI cost and energy of this branch's commits, as a pull request comment
    notes     share your AI cost per commit with your team, as git notes
    team      team numbers from those notes (used by the GitHub Action)
    export    one CSV row per AI-assisted commit
    sci       carbon intensity in the GSF SCI for AI format

  Options for one command: aimpg COMMAND --help
"""

from __future__ import annotations

import argparse
import inspect
import sys
import time
from pathlib import Path

from aimpg import share
from aimpg.attribution import attribute
from aimpg.gitkept import DAY
from aimpg.logs import DEFAULT_ROOT, iter_log_files, parse_logs
from aimpg.receipt import render
from aimpg.replay import cli as replay_cli
from aimpg import defaults as defaults_mod
from aimpg import scoreboard as scoreboard_mod
from aimpg.replay import verify as verify_mod

REPORT_URL = "https://kumarganduri.github.io/aimpg-scoreboard/report-1/"


def _version() -> str:
    from importlib import metadata

    try:
        return metadata.version("aimpg")
    except metadata.PackageNotFoundError:
        return "unknown"


def _common(p: argparse.ArgumentParser, days: int) -> None:
    p.add_argument("--days", type=int, default=days, help=f"window size in days (default {days})")
    p.add_argument("--logs", type=Path, default=DEFAULT_ROOT, help="Claude Code projects dir")
    p.add_argument("--codex-logs", type=Path, default=None, help="Codex sessions dir (default ~/.codex/sessions)")
    p.add_argument("--cursor-usage", type=Path, action="append", default=[], metavar="CSV",
                   help="Cursor usage export (cursor.com/dashboard → Usage → Export CSV); repeatable")
    p.add_argument("--cursor-repo", type=Path, default=None, help="repo the Cursor work was in (matches it to your commits by time)")
    p.add_argument("--cursor-user", default=None, help="only this User's rows (team exports)")
    p.add_argument("--fetch", action="store_true", help="git fetch each repo first (uses the network)")


def _analyze(args):
    from aimpg import codex_logs, cursor_usage

    now = time.time()
    since = now - args.days * DAY
    cursor_repo = str(args.cursor_repo.expanduser().resolve()) if args.cursor_repo else ""
    parsed = codex_logs.merge(
        parse_logs(iter_log_files(args.logs)),
        codex_logs.parse_codex(codex_logs.iter_files(args.codex_logs)),
        cursor_usage.parse_cursor([p.expanduser() for p in args.cursor_usage], cursor_repo, args.cursor_user),
    )
    return parsed, attribute(parsed, since, now, refresh=args.fetch), since, now


def _demo(args) -> int:
    """The normal receipt on made-up data, in a temp folder; the user's logs and history are never touched."""
    import tempfile

    from aimpg import demo, durable, ledger
    from aimpg.receipt import task_energy

    if args.share:
        print("--share isn't available with --demo: a share card should show your own numbers.")
        return 1
    with tempfile.TemporaryDirectory(prefix="aimpg-demo-") as tmp:
        args.logs, _ = demo.build(Path(tmp))
        args.codex_logs, args.cursor_usage = Path(tmp) / "no-codex", []
        parsed, attribution, since, now = _analyze(args)
        history = Path(tmp) / "ledger.json"
        # the demo's two months go into a throwaway history, so "working changes" can be judged as for a real user
        ledger.record(task_energy(attribute(parsed, now - 61 * DAY, now).tasks), history)
        judged = durable.judge(ledger.load(history), now)
        print("DEMO: made-up sample data (a small web app, two months of Claude Code). Run `aimpg report` for yours.\n")
        sys.stdout.write(render(parsed, attribution, since, now, judged))
    return 0


START = """aimpg: miles per gallon for AI coding. Everything runs on your machine; nothing is uploaded.

  Try one of these first:

    {aimpg} report --demo   a sample receipt, from made-up data
    {aimpg} report          what your AI coding cost, and how much of it lasted (reads Claude Code and Codex logs)
    {aimpg} repo            in a git repo: does AI-labelled code last as long as the rest?
    {aimpg} year ~/code     your year of coding with AI, with a card to share

  All commands: {aimpg} --help
"""


def _called_as() -> str:
    """How to type the command again: uvx runs from a cached folder that is not on the PATH."""
    return "uvx aimpg" if "archive-v" in sys.prefix or "environments-v" in sys.prefix else "aimpg"


def main(argv: list[str] | None = None) -> int:
    """Run a command. An ordinary mistake (a missing file, a folder that is not a repo) gets one line, not a traceback."""
    import json
    import os

    from aimpg.gitkept import GitError
    from aimpg.repo import NotARepo

    if not (sys.argv[1:] if argv is None else argv):
        print(START.format(aimpg=_called_as()), end="")
        return 0
    if os.environ.get("AIMPG_DEBUG"):  # show the traceback
        return _main(argv)
    try:
        code = _main(argv)
        sys.stdout.flush()  # here, so that a closed pipe is noticed inside the try
        return code
    except BrokenPipeError:  # `aimpg repo | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except json.JSONDecodeError as exc:
        why = f"that file is not valid JSON ({exc})"
    except (GitError, NotARepo) as exc:
        why = str(exc).strip().splitlines()[-1] if str(exc).strip() else "git failed"
    except OSError as exc:
        if exc.filename is None:
            raise
        why = f"{exc.strerror}: {exc.filename}"
    print(f"aimpg: {why}", file=sys.stderr)
    return 1


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aimpg", description=inspect.cleandoc(__doc__), formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"aimpg {_version()}")
    sub = parser.add_subparsers(dest="command", required=True)
    report_p = sub.add_parser("report", help="print the energy receipt")
    _common(report_p, 30)
    report_p.add_argument("--share", type=Path, nargs="?", const=Path("aimpg-receipt.svg"), default=None, metavar="FILE",
                          help="also write a share card (totals only; SVG, plus PNG where possible)")
    report_p.add_argument("--demo", action="store_true", help="a sample receipt from made-up data (no logs needed)")

    pr = sub.add_parser("pr", help="AI energy and cost of this branch's commits, as a PR comment")
    _common(pr, 90)
    pr.add_argument("--repo", type=Path, default=Path("."), help="repo to summarize (default: current folder)")
    pr.add_argument("--base", default="main", help="base branch (default main)")
    pr.add_argument("--post", action="store_true", help="add the summary as a comment on the open PR (uses gh)")

    export = sub.add_parser("export", help="one CSV row per AI-assisted commit")
    _common(export, 30)
    export.add_argument("--csv", type=Path, required=True, help="output file")
    export.add_argument("--no-subjects", action="store_true", help="leave commit messages out (privacy)")
    export.add_argument("--no-authors", action="store_true", help="leave author emails out (privacy)")

    sci_p = sub.add_parser("sci", help="carbon intensity in the GSF SCI for AI format (per token, commit, working change)")
    _common(sci_p, 30)
    sci_p.add_argument("--grid", type=float, default=None, help="grid intensity in g CO2e/kWh (default: world average)")
    sci_p.add_argument("--json", type=Path, default=None, help="also write the full disclosure as JSON")

    notes_p = sub.add_parser("notes", help="share your AI cost per commit with your team, as git notes (metadata only)")
    notes_p.add_argument("action", choices=("push", "write"), help="push: write notes on your commits and push them; write: local only")
    _common(notes_p, 30)
    notes_p.add_argument("--repo", type=Path, default=Path("."), help="repo to note (default: here)")
    notes_p.add_argument("--remote", default="origin")

    team_p = sub.add_parser("team", help="team numbers from aimpg git notes (used by the GitHub Action)")
    team_sub = team_p.add_subparsers(dest="team_command", required=True)
    tpr = team_sub.add_parser("pr", help="AI cost of this branch's commits")
    tpr.add_argument("--repo", type=Path, default=Path("."))
    tpr.add_argument("--base", default="origin/main", help="base ref (default origin/main)")
    trl = team_sub.add_parser("rollup", help="cost per working change and waste ratio for the team")
    trl.add_argument("--repo", type=Path, default=Path("."))
    trl.add_argument("--days", type=int, default=90)
    trl.add_argument("--min-group", type=int, default=5, help="people needed before numbers show (default 5)")

    live = sub.add_parser("live", help="live status line + post-commit note inside Claude Code")
    live.add_argument("action", choices=("install", "uninstall"))
    # no help=: argparse then leaves them out of --help (help=SUPPRESS would print "==SUPPRESS==")
    sub.add_parser("statusline")  # called by Claude Code
    hook = sub.add_parser("hook")  # called by Claude Code
    hook.add_argument("event", choices=("post-commit", "stop"))

    from aimpg import credits as credits_mod
    from aimpg import limits as limits_mod
    from aimpg import now as now_mod
    from aimpg import price as price_mod
    from aimpg import repo as repo_mod
    from aimpg import rules as rules_mod
    from aimpg import where as where_mod
    from aimpg import year as year_mod

    now_mod.add_parser(sub)
    price_mod.add_parser(sub)
    limits_mod.add_parser(sub)
    repo_mod.add_parser(sub)
    rules_mod.add_parser(sub)
    where_mod.add_parser(sub)
    credits_mod.add_parser(sub)
    year_mod.add_parser(sub)
    replay_cli.add_parser(sub)
    verify_mod.add_parser(sub)
    scoreboard_mod.add_parsers(sub)
    defaults_mod.add_parser(sub)
    from aimpg.replay import study_cli

    study_cli.add_parser(sub)
    sub.metavar = "COMMAND"
    sub._choices_actions.clear()  # the grouped list above is the list; argparse would print a second one
    args = parser.parse_args(argv)
    if args.command == "now":
        return now_mod.main(args)
    if args.command == "price":
        return price_mod.main(args)
    if args.command == "limits":
        return limits_mod.main(args)
    if args.command == "repo":
        return repo_mod.main(args)
    if args.command == "rules":
        return rules_mod.main(args)
    if args.command == "where":
        return where_mod.main(args)
    if args.command == "credits":
        return credits_mod.main(args)
    if args.command == "year":
        return year_mod.main(args)
    if args.command == "replay":
        return replay_cli.main(args)
    if args.command == "verify":
        return verify_mod.main(args)
    if args.command in ("submit", "scoreboard"):
        return scoreboard_mod.main(args)
    if args.command == "defaults":
        return defaults_mod.main(args)
    if args.command == "study":
        from aimpg.replay import study_cli

        return study_cli.main(args)
    if args.command in ("statusline", "hook", "live"):
        from aimpg import live as live_mod

        if args.command == "statusline":
            return live_mod.run_statusline(live_mod.previous_statusline())
        if args.command == "hook" and args.event == "stop":
            return now_mod.on_stop(live_mod._read_stdin_json())
        if args.command == "hook":
            return live_mod.run_post_commit_hook()
        try:
            if args.action == "install":
                exe, note = live_mod.launcher()
                if note:
                    print(note)
                if exe is None:
                    return 1
                print(live_mod.install(exe=exe))
            else:
                print(live_mod.uninstall())
        except live_mod.SettingsError as exc:
            print(exc)
            return 1
        return 0

    if args.command == "team":
        from aimpg import team

        repo = str(args.repo.resolve())
        if args.team_command == "pr":
            try:
                shas = share.branch_commits(args.repo, args.base)
            except RuntimeError as exc:  # stderr: the Action sends stdout to the markdown file
                print(f"Can't list this branch's commits: {exc}", file=sys.stderr)
                return 1
            sys.stdout.write(team.pr_markdown(team.pr_summary(repo, shas)))
        else:
            if args.days <= 0 or args.min_group <= 0:
                parser.error("--days and --min-group must be positive")
            sys.stdout.write(team.rollup_markdown(team.rollup(repo, days=args.days, min_group=args.min_group)))
        return 0

    if args.days <= 0:
        parser.error("--days must be positive")
    if getattr(args, "grid", None) is not None and args.grid < 0:
        parser.error("--grid can't be negative")
    from aimpg import codex_logs
    from aimpg.cursor_usage import CursorExportError

    if getattr(args, "demo", False):
        return _demo(args)
    # an existing but empty folder (a fresh Claude Code install) gets the same help as a missing one
    if not (args.cursor_usage or next(iter_log_files(args.logs), None) or next(codex_logs.iter_files(args.codex_logs), None)):
        codex_root = args.codex_logs or codex_logs.DEFAULT_ROOT
        print(f"No AI coding logs found (looked for Claude Code in {args.logs} and Codex in {codex_root}).\n"
              "  Logs somewhere else?  aimpg report --logs DIR   or   aimpg report --codex-logs DIR\n"
              "  Using Cursor?         export usage from cursor.com/dashboard, then: aimpg report --cursor-usage FILE.csv\n"
              "  Just looking?         aimpg report --demo   (a sample receipt from made-up data)\n"
              "  No logs, but a repo?  aimpg repo   or   aimpg year ~/code   (they read git history only)\n"
              f"  No logs yet?          see what each model costs per solved task on real commits: {REPORT_URL}")
        return 0 if args.command == "report" else 1  # nothing was exported, noted or measured: a script should notice
    for path in args.cursor_usage:
        if not path.expanduser().is_file():
            print(f"Cursor export not found: {path}")
            return 1
    try:
        parsed, attribution, since, now = _analyze(args)
    except CursorExportError as exc:
        print(f"Can't read the Cursor export: {exc}")
        return 1

    if args.command == "export":
        rows = share.csv_rows(attribution, subjects=not args.no_subjects, authors=not args.no_authors)
        share.write_csv(rows, args.csv)
        print(f"Wrote {len(rows)} commits to {args.csv}")
        return 0
    if args.command == "pr":
        try:
            shas = share.branch_commits(args.repo, args.base)
        except RuntimeError as exc:
            print(f"Can't list this branch's commits: {exc}")
            return 1
        markdown = share.pr_markdown(attribution, shas, args.repo.resolve().name)
        sys.stdout.write(markdown)
        if args.post:
            try:
                share.post_comment(markdown, args.repo)
            except RuntimeError as exc:
                print(f"\nNot posted: {exc}")
                return 1
            print("\nPosted to the pull request.")
        return 0

    from aimpg import durable, ledger
    from aimpg.receipt import task_energy

    if args.command == "notes":
        from aimpg import team
        from aimpg.gitkept import GitError, repo_root

        repo = repo_root(str(args.repo.resolve()))
        if repo is None:
            print(f"{args.repo} is not a git repo.")
            return 1
        try:
            written, _ = team.write_notes(repo, task_energy(attribution.tasks))
            print(f"Wrote {written} notes on your AI-assisted commits in {repo} ({team.FULL_REF}; metadata only).")
            if args.action == "push":
                print(team.push(repo, args.remote) + ". Your team's GitHub Action can now include them.")
        except GitError as exc:
            print(f"notes: {exc}")
            return 1
        return 0

    if args.command == "sci":
        from aimpg import sci

        ledger.record(task_energy(attribution.tasks), ledger.LEDGER, since)
        judged = durable.judge(ledger.load(ledger.LEDGER), now)
        in_window = [r for r in parsed.requests if r.ts >= since]
        result = sci.compute(in_window, len(attribution.tasks), judged,
                             grid=args.grid if args.grid is not None else sci.default_grid(), period=(since, now))
        sys.stdout.write(sci.render(result))
        if args.json:
            sci.write(result, args.json)
            print(f"\nFull disclosure (boundary, inputs, sources, ranges): {args.json}")
        return 0

    # LEDGER passed explicitly: the defaults are bound at import, so a patched LEDGER (tests) would be ignored
    ledger.record(task_energy(attribution.tasks), ledger.LEDGER, since)
    judged = durable.judge(ledger.load(ledger.LEDGER), now)
    sys.stdout.write(render(parsed, attribution, since, now, judged))
    if args.share:
        from aimpg import card

        n = card.numbers(parsed, attribution, since, now, judged)
        try:
            svg_path, png_path = card.write(n, args.share)
        except Exception as exc:  # the receipt above is already printed; a renderer problem must not hide it
            svg_path, png_path = args.share.with_suffix(".svg"), None
            if not svg_path.is_file():
                print(f"\nCouldn't write the share card: {exc}")
                return 1
            print(f"\n(Couldn't render the PNG: {exc}; the SVG is still written.)")
        print(f"\nShare card: {png_path or svg_path} (totals only: no repo names, commit messages or code)")
        print(f"Post text:  {card.post_text(n)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
