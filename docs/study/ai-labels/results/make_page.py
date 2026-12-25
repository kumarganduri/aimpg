"""The summary page for the field study, from report.json and repos.csv. Free; nothing is computed here.

    python docs/study/ai-labels/results/make_page.py OUT.html [REPORT1_PAGE.html]

The page reuses the stylesheet of Report No. 1's page (second argument, default ../../report-1's built page
in a sibling aimpg-scoreboard checkout), so both pages look alike. It expects explainer.mp4 and explainer.jpg
(the one-minute video and its first frame) next to it on the site.
"""

import csv
import json
import math
import re
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
WRITEUP = "https://github.com/kumarganduri/aimpg/blob/main/docs/study/ai-labels/results/RESULTS.md"
FOLDER = "https://github.com/kumarganduri/aimpg/tree/main/docs/study/ai-labels"
URL = "https://kumarganduri.github.io/aimpg-scoreboard/ai-labels/"
LO, HI, W, PAD = 0.3, 4.0, 760, 24


def x(ratio: float) -> float:
    r = min(max(ratio, LO), HI)
    return PAD + (math.log(r) - math.log(LO)) / (math.log(HI) - math.log(LO)) * (W - 2 * PAD)


def chart(primary: dict, repos: list[dict]) -> str:
    """Each repo's size-adjusted ratio as a dot on a log axis; the overall ratio and its interval on top."""
    placed: list[tuple[float, int]] = []
    dots = []
    for r in sorted(repos, key=lambda r: float(r["size_adjusted_ratio"])):
        cx = x(float(r["size_adjusted_ratio"]))
        level = 0
        while any(lv == level and abs(px - cx) < 11 for px, lv in placed):
            level += 1
        placed.append((cx, level))
        dots.append(f'<circle class="repo" cx="{cx:.1f}" cy="{96 + level * 12}" r="5"><title>{escape(r["repo"])}: '
                    f'{float(r["size_adjusted_ratio"]):.2f} ({int(r["labelled"]):,} AI-labelled, {int(r["other"]):,} other commits)</title></circle>')
    height = 96 + (max(lv for _, lv in placed) + 1) * 12 + 30
    ticks = "".join(f'<line class="grid" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="30" y2="{height - 24}"/>'
                    f'<text class="tick" x="{x(t):.1f}" y="{height - 6}" text-anchor="middle">{t:g}×</text>' for t in (0.33, 0.5, 0.8, 1.25, 2, 3))
    lo, hi = primary["ci"]
    return (f'<svg viewBox="0 0 {W} {height}" role="img" aria-label="Each repo\'s ratio of rework rates, AI-labelled to other commits. '
            f'Overall {primary["ratio"]:.2f}, 95% interval {lo:.2f} to {hi:.2f}.">'
            f'<rect x="{x(0.8):.1f}" y="30" width="{x(1.25) - x(0.8):.1f}" height="{height - 54}" fill="var(--accent-soft)" opacity=".55"/>'
            f'{ticks}<line class="one" x1="{x(1):.1f}" x2="{x(1):.1f}" y1="24" y2="{height - 24}"/>'
            f'<text class="tick" x="{x(1):.1f}" y="16" text-anchor="middle">1× = same</text>'
            f'<line class="ci" x1="{x(lo):.1f}" x2="{x(hi):.1f}" y1="60" y2="60"/>'
            f'<rect class="point" x="{x(primary["ratio"]) - 6:.1f}" y="54" width="12" height="12"/>'
            f'<text class="tick" x="{x(hi) + 10:.1f}" y="64">all 60 repos: {primary["ratio"]:.2f}×</text>{"".join(dots)}</svg>')


def row(name: str, c: dict) -> str:
    return (f'<tr><th scope="row">{escape(name)}</th><td class="num">{c["labelled_rate"]:.1%}</td><td class="num">{c["other_rate"]:.1%}</td>'
            f'<td class="num">{c["ratio"]:.2f}× <small>{c["ci"][0]:.2f} to {c["ci"][1]:.2f}</small></td>'
            f'<td class="num">{c["lower_in"]} / {c["higher_in"]} / {c["same_in"]}</td></tr>')


def main(out: str, style_from: str | None = None) -> None:
    rep = json.loads((HERE / "report.json").read_text())
    repos = list(csv.DictReader(open(HERE / "repos.csv")))
    source = Path(style_from) if style_from else HERE.parents[3].parent / "aimpg-scoreboard" / "report-1" / "index.html"
    head = source.read_text()
    fonts = "".join(re.findall(r'<link rel="(?:preconnect|stylesheet)"[^>]*>', head))
    style = re.search(r"<style>.*?</style>", head, re.S).group(0)
    p, s = rep["primary"], rep["secondary"]
    known = [r["repo"] for r in repos if r["repo"] in ("python/cpython", "rails/rails", "pandas-dev/pandas", "electron/electron", "apache/kafka", "getsentry/sentry")]
    title = "Do AI-labelled commits last? About as long as the rest"
    desc = (f"In 60 popular open-source projects, {p['labelled']:,} commits labelled as AI-written were reworked {p['ratio']:.2f} times as often "
            f"as the {p['other']:,} other commits: about the same. Pre-registered; all data public.")
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title}</title>
<meta name="description" content="{escape(desc)}">
<meta property="og:type" content="article"><meta property="og:url" content="{URL}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{escape(desc)}">
{fonts}
{style}</head><body><div class="wrap">
<div class="eyebrow">AI Coding MPG · Field study</div>
<h1>{title}</h1>
<p class="lede">In 60 popular open-source projects, commits that carry an AI coding tool's label were rewritten slightly less often
than the commits next to them. The gap is about 7%, which the plan fixed in advance as too small to matter. The method was frozen
before any of these projects was analyzed, and every number can be recomputed from the published data.</p>
<p style="background:var(--accent-soft);border-left:4px solid var(--accent);border-radius:6px;padding:12px 16px;margin-top:20px"><b>Correction, 25 December 2026:</b> after publishing, I found that my measure
counted moved code as deleted. Renaming or splitting a file made its lines look reworked. I read all 60 projects again at the same commits,
this time following moved lines to their new file. Both rates come down: AI-labelled 18.6% (was 23.7%), other 20.4% (was 25.2%). The
conclusion is the same: about the same, 0.91 times as often (was 0.93). Single projects moved more, and six of the 60 changed direction, so
treat the per-project numbers with care. The figures below are the ones first published.
<a href="https://github.com/kumarganduri/aimpg/blob/main/docs/study/ai-labels/results/RESULTS.md">Details</a></p>
<div class="facts">
<div><b>60</b>open-source repos</div><div><b>{p['labelled']:,}</b>AI-labelled commits</div><div><b>{p['other']:,}</b>other commits</div><div><b>{p['ratio']:.2f}×</b>as often reworked</div>
</div>

<h2>In one minute</h2>
<p>Why this was measured, what was found, and how to try it on your own repo. No sound.</p>
<figure style="padding:0;overflow:hidden"><video controls muted playsinline preload="metadata" poster="explainer.jpg"
style="display:block;width:100%;max-width:640px;margin:0 auto" aria-label="A 57-second silent video: why aimpg exists, what it does,
and the study's result (AI-labelled commits were rewritten about as often as the rest)."><source src="explainer.mp4" type="video/mp4"></video></figure>

<h2>The result</h2>
<p>A commit counts as <b>reworked</b> when, within 30 days, later commits deleted 30% or more of the lines it added.
That happened to <b>{p['labelled_rate']:.1%}</b> of AI-labelled commits and <b>{p['other_rate']:.1%}</b> of the others.</p>
<figure><figcaption><b>AI-labelled vs other commits:</b> how many times as often reworked <span class="tag">about the same</span>
<span class="verdict">Comparing like with like (same repo, same size of commit): {p['ratio']:.2f}×, 95% interval {p['ci'][0]:.2f} to {p['ci'][1]:.2f}.</span></figcaption>
{chart(p, repos)}</figure>
<p class="legend">The square is the result over all 60 repos with its 95% interval. Each dot is one repo; hover or tap one for its name.
Left of the dashed line means AI-labelled commits were reworked less often. The shaded band (0.80× to 1.25×) is what the plan called
"about the same" before the data was read. AI-labelled commits were reworked less often in {p['lower_in']} repos, more often in
{p['higher_in']}, and about as often in {p['same_in']}.</p>
<p>The interval does not include 1, so the small difference is unlikely to be chance. The plan also required the same direction in at
least 70% of the repos before saying "reworked less often", and it holds in {p['lower_in'] / 60:.0%}. So the statement is
<b>"about the same"</b>.</p>

<h2>Try it on your own repo</h2>
<p>The same comparison runs on any git repo in one line. It reads git history only: no logs, no model, nothing uploaded.</p>
<p><code>uvx aimpg repo</code></p>
<p>It shows how many of your commits carry an AI label, how often each group was reworked, and the same by size of commit.</p>

<h2>What was compared</h2>
<ul>
<li><b>AI-labelled:</b> the commit message has a co-author or "generated with" line naming an AI coding tool (Claude, Copilot, Cursor,
Codex and others), or the tool is the commit's author.</li>
<li><b>Other:</b> every other commit in the same repo. Dependency and CI bots are left out.</li>
<li><b>Which repos:</b> chosen by a rule fixed in advance. From GitHub's most-starred projects in ten languages, the first 60 (by
stars) that had at least 100 AI-labelled and 100 other code commits in 2026, among them
{", ".join(escape(k.split("/")[1]) for k in known)}. 184 repos were read to find them. The 24 repos of an earlier trial run were left out.</li>
<li><b>Which commits:</b> code commits on the default branch from January 2026, each at least 30 days old.</li>
</ul>

<h2>Other measures</h2>
<p>These were named in advance as secondary. None is a headline, and all point the same way.</p>
<div class="tablewrap"><table>
<thead><tr><th>Measure</th><th>AI-labelled</th><th>Other</th><th>Ratio <small>95% interval</small></th><th>Repos lower / higher / same</th></tr></thead>
<tbody>{row("Reworked: 30% deleted in 30 days (primary)", p)}{row("50% deleted in 30 days", s["at least 50% deleted in 30 days"])}
{row("30% deleted in 14 days", s["at least 30% deleted in 14 days"])}{row("Reworked by a commit titled as a fix", s["reworked by a fix-titled commit"])}
{row("Reverted outright", s["reverted"])}{row("Small commits (1 to 20 lines)", s["commits with 1 to 20 added lines"])}
{row("Large commits (more than 100 lines)", s["commits with more than 100"])}</tbody></table></div>

<h2>What this does not say</h2>
<ul>
<li><b>It does not say AI-written code is as good as human-written code.</b> Labels are voluntary. Much AI-assisted work carries no
label and sits in the "other" group, which pulls the two rates together.</li>
<li><b>It is not an experiment.</b> People choose when to use a tool and when to label. Labelled commits may differ in task, author
and review. Only repo and commit size are adjusted for.</li>
<li><b>"Reworked" is not "wrong".</b> Deleting lines can be normal iteration.</li>
<li><b>Only merged work is visible.</b> AI work that review rejected never reaches the default branch.</li>
<li><b>Popular open-source projects only.</b> Nothing here speaks for private codebases.</li>
</ul>

<h2>What went wrong</h2>
<ul>
<li><b>The label detector was checked on 200 random commits, by Claude and not by a person.</b> Of 100 AI-labelled commits, 1 was wrong:
a release bot counted as Codex. Of 100 other commits, 5 plainly say an AI tool helped, in wording the detector did not look for.</li>
<li><b>One check was added afterwards</b> and is marked as not pre-registered: the result without the repo where that bot commits is
the same, 0.93× (0.88 to 0.98).</li>
<li>The detector has since been fixed in aimpg. The study's numbers were produced with the earlier rule and are unchanged.</li>
</ul>

<h2>Check it yourself</h2>
<ul>
<li><a href="{WRITEUP}">The full write-up</a>: every repo's own numbers, all secondary results, and the deviations.</li>
<li><a href="{FOLDER}/PREREGISTRATION.md">The pre-registration</a>, frozen in commit <code>9b2955b</code> before the run.</li>
<li><a href="{FOLDER}/results">The data and scripts</a>: the commit rows of all 60 repos, the candidate list, and the 200 hand-checked commits.</li>
</ul>

<footer>AI Coding MPG field study · December 2026 · <a href="https://github.com/kumarganduri/aimpg">github.com/kumarganduri/aimpg</a> ·
<a href="../report-1/">Report No. 1</a><br>Disclosure: aimpg is built by one developer using Claude Code, with no affiliation to any
tool vendor. Claude is one of the tools whose labels are counted, and Claude ran the analysis and the hand check. No model was called
to produce the numbers, and the study cost nothing to run.</footer>
</div></body></html>
"""
    Path(out).write_text(page)


if __name__ == "__main__":
    main(*sys.argv[1:3])
