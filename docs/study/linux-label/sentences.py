"""Linux commits that say AI helped in any form: a label line, or a plain sentence such as "An LLM was used to draft this fix".

    uv run python docs/study/linux-label/sentences.py linux.git docs/study/linux-label/sentences.json

`aimpg credits` counts label lines only. After the kernel dropped its label some people wrote a sentence instead, so this
adds those: a sentence that names an AI tool or model together with a word for making the change (drafted, prepared, helped,
assisted ...). Trailer lines and known false friends (the Copilot key, the Opus codec, Gemini Lake) are left out. It is a word match.
Of 30 matches picked at random from after the change, all 30 were about AI helping to find, write or review it. Of 40
more, read later by a second AI agent, 2 were not."""

import json
import re
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from aimpg.credits import earlier, parse_change, same_people
from aimpg.labels import ai_tool, is_other_bot

MODEL = re.compile(r"claude|anthropic|chatgpt|openai|codex|copilot|gemini(?! ?lake)|\bllms?\b|deepseek|qwen|\bkimi\b|\bglm-?\d|\bgrok\b|\bai\b"
                   r"|language model|hermes agent|coding (?:agent|assistant)", re.I)
MADE = re.compile(r"assistance|assisted (?:with|in)|assistant|coding|help\w*|draft\w*|generated|written|wrote|write|prepar\w+|develop\w*|produced|fixed", re.I)
NOT_AI_HELP = re.compile(r"copilot key|copilot\+|\bopus codec|ryzen ai|sashiko (?:ai )?(?:review|report|bot|point|flag|not|found)|gemini ?lake", re.I)
TRAILER = re.compile(r"^\s*(?:[A-Za-z][\w-]*-(?:by|with|to|id|bugs|commit)|cc|closes|link|fixes|v\d+|\[)\b.*?[:\]]", re.I)


def says_so(body: str) -> bool:
    text = "\n".join("" if TRAILER.match(line) else line for line in body.split("\n")[1:])
    return any(MODEL.search(s) and MADE.search(s) and not NOT_AI_HELP.search(s)
               for para in re.split(r"\n\s*\n", text) for s in re.split(r"(?<=[.!?])\s+", " ".join(para.split())))


def main(repo: str, out: str | None = None) -> None:
    log = subprocess.run(["git", "-C", repo, "log", "--no-merges", "--since=2026-01-01T00:00:00Z", "--format=%x1e%at%x1f%aN%x1f%aE%x1f%B"],
                         capture_output=True, text=True, errors="replace", check=True).stdout
    rows, weeks = [], defaultdict(lambda: [0, 0, 0])  # week -> commits, with a label, with a label or a sentence
    for rec in log.split("\x1e")[1:]:
        when, name, email, body = rec.split("\x1f", 3)
        label = ai_tool(body, name, email)
        if not label and is_other_bot(name, email):
            continue
        said = label or ("sentence" if says_so(body) else None)
        rows.append((int(when), email.lower(), said))
        day = datetime.fromtimestamp(int(when), timezone.utc).date()
        week = day - timedelta(day.weekday())
        if date(2026, 1, 5) <= week <= date(2026, 12, 7):  # later weeks: most of what was written is not merged yet
            for i, yes in enumerate((True, label, said)):
                weeks[str(week)][i] += bool(yes)
    start, end = parse_change("2026-10-09..2026-10-21")

    def share(a: str, b: str) -> dict:
        lo, hi = parse_change(f"{a}..{b}")
        x = [r[2] for r in rows if lo <= r[0] < hi]
        return {"commits": len(x), "label": round(sum(bool(t) and t != "sentence" for t in x) / len(x), 3), "any": round(sum(bool(t) for t in x) / len(x), 3)}

    facts = {"september": share("2026-09-01", "2026-10-01"), "november": share("2026-11-01", "2026-12-01"), "december_1_to_13": share("2026-12-01", "2026-12-14"),
             "same_people": same_people(rows, start, end), "earlier": earlier(rows, start, end), "weeks": [[k, *v] for k, v in sorted(weeks.items())]}
    if out:
        with open(out, "w") as f:
            json.dump(facts, f, indent=1)
    print(json.dumps({k: v for k, v in facts.items() if k != "weeks"}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
