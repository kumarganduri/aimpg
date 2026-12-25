"""Sensitivity check on the field study: the same 60 repos, commits and rule, but a line that a later commit MOVES to another
file is followed there instead of counting as deleted. A move: in one commit, the two files share at least 5 lines of 20+
characters deleted from one and added to the other. Usage: moved_code.py owner/repo DATADIR OUTDIR, with DATADIR from data.tar.gz (git only)."""
import bisect, json, os, shutil, subprocess, sys, time
from pathlib import Path
from aimpg import gitkept, labels
D = 86400
SINCE = time.mktime((2026, 1, 1, 0, 0, 0, 0, 0, 0))

name = sys.argv[1]; key = name.replace('/', '__')
old = json.loads((Path(sys.argv[2]) / f'{key}.json').read_text())
out = Path(sys.argv[3]) / "out" / f'{key}.json'; out.parent.mkdir(parents=True, exist_ok=True)
if out.exists(): sys.exit(0)
t0 = time.time(); dest = Path(sys.argv[3]) / 'work' / key; dest.parent.mkdir(exist_ok=True)
try:
    for a in range(3):
        shutil.rmtree(dest, ignore_errors=True)
        r = subprocess.run(['git', 'clone', '-q', '--single-branch', '--no-tags', '--shallow-since=2025-12-01', f'https://github.com/{name}.git', str(dest)],
                           capture_output=True, text=True, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
        if r.returncode == 0: break
        time.sleep(15)
    else: raise RuntimeError(r.stderr[-200:])
    head = old['head']
    msgs = labels.messages(str(dest), SINCE, head)
    cs = sorted((c for c in gitkept.load_commits(str(dest), SINCE, refs=[head], reflog=False) if c.sha in msgs), key=lambda c: c.ts)
    ts = [c.ts for c in cs]; idx = {c.sha: i for i, c in enumerate(cs)}
    inv, memo = {}, {}
    def pairs(j, p):
        if (j, p) not in memo:
            if j not in inv:
                w = inv[j] = {}
                for q, ls in cs[j].added.items():
                    for l in ls: w.setdefault(l, []).append(q)
            n = {}
            for l in cs[j].removed[p]:
                if len(l) >= 20:
                    for q in inv[j].get(l, ()):
                        if q != p: n[q] = n.get(q, 0) + 1
            memo[j, p] = {q for q, k in n.items() if k >= 5}
        return memo[j, p]
    rows, mism = [], 0
    for r in old['rows']:
        if not r['code']: continue
        i = idx.get(r['sha'])
        if i is None: mism += 1; continue
        c = cs[i]; add = {p: v for p, v in c.added.items() if v}; tot = sum(map(len, add.values()))
        hi = bisect.bisect_right(ts, c.ts + 30 * D)
        res = []
        for follow in (False, True):
            loc = {p: set(v) for p, v in add.items()}; gone = 0
            if follow and res[0] == 0: res.append(0.0); continue
            for j in range(i + 1, hi):
                if cs[j].ts <= c.ts: continue
                R = cs[j].removed
                for p in [p for p in loc if p in R]:
                    h = loc[p] & R[p]
                    if not h: continue
                    loc[p] -= h
                    ok = pairs(j, p) if follow else ()
                    for l in h:
                        q = next((q for q in inv[j].get(l, ()) if q in ok), None) if ok else None
                        if q: loc.setdefault(q, set()).add(l)
                        else: gone += 1
            res.append(round(gone / tot, 4))
        mism += abs(res[0] - r['gone30']) > 0.0002
        rows.append({'sha': r['sha'], 'tool': r['tool'], 'added': r['added'], 'code': True, 'old30': r['gone30'], 'gone30': res[1]})
    out.write_text(json.dumps({'repo': name, 'mismatch': mism, 'rows': rows}))
    print(f'{name} rows {len(rows)} mismatch {mism} {time.time()-t0:.0f}s', flush=True)
except Exception as e:
    print(f'{name} ERROR {type(e).__name__} {str(e)[:200]}', flush=True)
finally:
    shutil.rmtree(dest, ignore_errors=True)
