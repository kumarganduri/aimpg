"""Build the web page of this study from sentences.json and facts.json, so the page cannot drift from the numbers.

    python docs/study/linux-label/make_page.py ~/aimpg-scoreboard

Writes linux-label/index.html there. The styles are taken from the ai-labels page next to it. The figure for the other
projects is not in the two files (it comes from 463 separate histories) and is given below.
"""

import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
OTHERS = {"projects": 463, "september": 16, "november": 20, "change": "+4.1 points, 95% interval +2.7 to +5.6"}
URL = "https://kumarganduri.github.io/aimpg-scoreboard/linux-label/"
REPO = "https://github.com/kumarganduri/aimpg/tree/main/docs/study/linux-label"


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def chart(weeks: list) -> str:
    day = lambda s: date.fromisoformat(s).toordinal()  # noqa: E731
    a, b = day(weeks[0][0]), day(weeks[-1][0])
    x = lambda s: 48 + (day(s) - a) / (b - a) * 690  # noqa: E731
    y = lambda p: 270 - p / 20 * 230  # noqa: E731
    out = [f'<line class="grid" x1="48" x2="742" y1="{y(p)}" y2="{y(p)}"/><text class="tick" x="40" y="{y(p) + 4}" text-anchor="end">{p}%</text>' for p in (0, 5, 10, 15, 20)]
    out += [f'<text class="tick" x="{x(f"2026-{m}"):.0f}" y="292" text-anchor="{k}">{n}</text>'
            for m, n, k in (("01-05", "Jan", "start"), ("04-01", "Apr", "middle"), ("07-01", "Jul", "middle"), ("10-01", "Oct", "middle"), ("12-01", "Dec", "middle"))]
    out += [f'<rect x="{x("2026-10-08"):.1f}" y="40" width="{x("2026-10-21") - x("2026-10-08"):.1f}" height="230" fill="var(--accent-soft)"/>',
            f'<text class="tick" x="{x("2026-10-08") - 6:.1f}" y="34" text-anchor="end" style="fill:var(--accent)">label dropped, 8 to 21 Oct</text>']
    for i, colour in ((2, "var(--dot)"), (3, "var(--accent)")):
        out += [f'<polyline fill="none" stroke="{colour}" stroke-width="3" stroke-linejoin="round" points="' + " ".join(f"{x(w[0]):.1f},{y(100 * w[i] / w[1]):.1f}" for w in weeks) + '"/>']
    out += [f'<circle cx="{x(w[0]):.1f}" cy="{y(100 * w[3] / w[1]):.1f}" r="7" fill="transparent"><title>Week of {w[0]}: {w[3]:,} of {w[1]:,} commits ({100 * w[3] / w[1]:.1f}%), '
            f"{w[2]:,} with a label line</title></circle>" for w in weeks]
    return f'<svg viewBox="0 0 760 300" role="img" aria-label="Share of Linux commits that say AI helped, by week in 2026: near zero in January, 18% in September, about 5% in November.">{"".join(out)}</svg>'


def page(s: dict, f: dict, style: str) -> str:
    sep, nov, dec, p, c = s["september"], s["november"], s["december_1_to_13"], s["same_people"], f["change"]
    runs = lambda e: f"{pct(min(x['stopped'] / x['people'] for x in e))} to {pct(max(x['stopped'] / x['people'] for x in e))}"  # noqa: E731
    title = "Linux dropped its AI label. Then AI “disappeared.”"
    what = f"In September 2026, {pct(sep['any'])} of Linux commits said AI helped. In November, after the kernel dropped its Assisted-by label, {pct(nov['any'])} did. Method, limits and data."
    row = lambda name, d: f'<tr><th>{name}</th><td class="num">{d["commits"]:,}</td><td class="num">{pct(d["any"])}</td><td class="num">{pct(d["label"])}</td></tr>'  # noqa: E731
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title}</title>
<meta name="description" content="{what}">
<meta property="og:type" content="article"><meta property="og:url" content="{URL}">
<meta property="og:title" content="{title}"><meta property="og:description" content="{what}">
<meta property="og:image" content="{URL}chart.png"><meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@112,600;112,800&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
{style}<style>table {{ min-width:0; }} tbody th {{ font-weight:500; }}</style></head><body><div class="wrap">
<div class="eyebrow">AI Coding MPG · Field study</div>
<h1>{title}</h1>
<p class="lede">In September 2026, {pct(sep['any'])} of the commits written for Linux said AI had helped. In November, about {pct(nov['any'])} did. I doubt the developers
stopped using AI in a month. The kernel dropped the standard line for saying so.</p>
<div class="facts">
<div><b>{pct(sep['any'])} → {pct(nov['any'])}</b>of Linux commits, Sept to Nov</div><div><b>{p['stopped']} of {p['people']}</b>people stopped saying it</div>
<div><b>{OTHERS['september']}% → {OTHERS['november']}%</b>average of {OTHERS['projects']} other projects</div>
</div>

<h2>What changed</h2>
<p>In January 2026 kernel developers added a request to their documentation (in the main tree from February): patches made with help from an AI tool should carry an <code>Assisted-by:</code> line. The maintainers
<a href="https://lwn.net/Articles/1099594/">agreed to drop the request</a> on 8 October, and
<a href="https://github.com/torvalds/linux/commit/1e035297">the change</a> reached the main branch on 21 October. The kernel’s
<a href="https://github.com/torvalds/linux/blob/master/Documentation/process/generated-content.rst">general guidelines</a> still ask people to be open about the tools
they used, in the email that introduces their patches and in the commit message. What went away is the standard line. The emails mostly don’t end up in git, so they are not counted here.</p>

<h2>Every commit of the year</h2>
<figure><figcaption><b>Share of Linux commits that say AI helped</b><span class="verdict">By the week each commit was written. On a computer, hover over a week for its numbers.</span></figcaption>
{chart(s['weeks'])}
</figure>
<p class="legend"><span style="color:var(--accent)">■</span> in a label line or a plain sentence such as “An LLM was used to draft this fix” &nbsp; <span style="color:var(--dot)">■</span> in a label line only</p>
<div class="tablewrap"><table><thead><tr><th>Written in</th><th>Commits</th><th>Say AI helped</th><th>With a label line</th></tr></thead><tbody>
{row("September", sep)}{row("November", nov)}{row("1 to 13 December", dec)}</tbody></table></div>
<p>Some people swapped the label for a sentence. Counting labels alone would have made the drop look bigger than it was.</p>

<h2>The same people, before and after</h2>
<p>An average can fall because the crowd changed. So I followed {p['people']} people who had said AI helped in the 30 days before the change, and who wrote more
commits in the 30 days after it. <b>{p['stopped']} of them ({pct(p['stopped'] / p['people'])}) never said it again in that time.</b></p>
<p>Some people always drop out, because nobody mentions AI every month. The same test at eight earlier dates gave {runs(s['earlier'])}. Counting label lines only,
it was {c['stopped']} of {c['people']} ({pct(c['stopped'] / c['people'])}), against {runs(c['earlier'])} before.</p>

<h2>Elsewhere it went up</h2>
<p>Across {OTHERS['projects']} other popular projects with at least 20 commits in both months, the average share of commits crediting AI rose from
{OTHERS['september']}% to {OTHERS['november']}% ({OTHERS['change']}). Most of that came from about one project in ten. The typical project
rose by about half a point: 250 rose, 150 fell and 63 did not change. These are counted by the month a commit landed in the project.</p>

<h2>What this does not show</h2>
<ul>
<li>That people stopped using AI, or are hiding it. It shows that they stopped saying so in the commit.</li>
<li>Why each person stopped. Nobody was asked.</li>
<li>What happens next. It is one project, and one month after the change.</li>
<li>Commits not merged yet. Some written in November were still waiting on 25 December, and are missing. At the same point in its life September
read 15%, and it reads 18% now. So November may still rise by a few points, but that is not the fall.</li>
<li>Every way of saying it. Plain sentences are found by matching words. Of 40 from November read by a second AI agent, 2 were not about AI helping, and phrases such as
“discovered by an LLM” are missed. A broader match gives about 6% for November.</li>
<li>How much AI is used. A credit is a line somebody, or their tool, wrote.</li>
</ul>

<h2>Check it, or try it on your repo</h2>
<ul>
<li><a href="{REPO}">Method, scripts and data</a>. If you find a mistake, please <a href="https://github.com/kumarganduri/aimpg/issues">say so</a>.</li>
<li><code>uvx aimpg credits</code> shows the same for any git repo: how many commits credit AI, month by month. It reads git history on your machine and uploads nothing.</li>
<li><a href="../ai-or-never/">AI or Never?</a> A one-minute game: which famous projects say AI helped, and which never did?</li>
</ul>
<footer>By Kumar Ganduri, who makes aimpg, the free tool used here. Built with Claude Code; Claude ran the analysis. History read on 25 December 2026.</footer>
</div></body></html>
'''


def main(site: str) -> None:
    site = Path(site).expanduser()
    source = (site / "ai-labels" / "index.html").read_text()
    style = source[source.index("<style>"):source.index("</style>") + len("</style>")]
    out = site / "linux-label"
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(page(json.loads((HERE / "sentences.json").read_text()), json.loads((HERE / "facts.json").read_text()), style))
    print(f"wrote {out / 'index.html'}")


if __name__ == "__main__":
    main(sys.argv[1])
