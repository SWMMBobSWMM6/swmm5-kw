#!/usr/bin/env python3
"""Summarise the v1.3 what-if passes with FLAT (results/gate_whatif_v13_141.jsonl, _115.jsonl)
against the v1.2 what-if records (results/gate_whatif.jsonl). Writes results/v13_whatif.json.

  python3 tools/v13_whatif_summary.py
"""
import json, os, collections, math
R = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
def load(f): return [json.loads(l) for l in open(os.path.join(R, 'results', f))] if os.path.exists(os.path.join(R, 'results', f)) else []
def num(x):
    try: v = float(x); return None if math.isnan(v) else v
    except (TypeError, ValueError): return None
out = {}
for tag, f, keys in (('141', 'gate_whatif_v13_141.jsonl', ['m111f16']), ('115', 'gate_whatif_v13_115.jsonl', ['m11f16', 'm111f16'])):
    rows = load(f); res = {'models': len(rows)}
    for k in keys:
        rc = collections.Counter(); errs = collections.Counter(); conts = []; ex = collections.defaultdict(list)
        for r in rows:
            m = r.get(k)
            if not m: rc['not run'] += 1; continue
            c = m.get('rc'); rc[str(c)] += 1
            if c == 0:
                v = num(m.get('continuity'))
                if v is not None: conts.append((v, r['inp']))
            else:
                for e in (m.get('errors') or []): errs[e] += 1
                ex[str(c)].append(r['inp'])
        ok = [v for v, _ in conts]
        res[k] = dict(rc=dict(rc), errors=dict(errs), ran=len(conts),
                      within_1pct=sum(1 for v in ok if abs(v) <= 1), from_1_to_5=sum(1 for v in ok if 1 < abs(v) <= 5), beyond_5=sum(1 for v in ok if abs(v) > 5),
                      largest=sorted(conts, key=lambda x: -abs(x[0]))[:6], examples={c: v[:4] for c, v in ex.items()})
    out[tag] = res
json.dump(out, open(os.path.join(R, 'results', 'v13_whatif.json'), 'w'), indent=1)
print(json.dumps(out, indent=1)[:4000])
