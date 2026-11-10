"""Self-check for render.py output geometry."""
import itertools, sys
from render import build

info, routes, pos = build(sys.argv[1], sys.argv[2])
errs = []
for (a, ra), (b, rb) in itertools.combinations(pos.items(), 2):
    if ra[0] < rb[0] + rb[2] and rb[0] < ra[0] + ra[2] and ra[1] < rb[1] + rb[3] and rb[1] < ra[1] + ra[3]:
        errs.append(f'table overlap {a} {b}')
segs = []
for k, (r, pts) in enumerate(routes):
    for p, q in zip(pts, pts[1:]):
        if p[0] != q[0] and p[1] != q[1]:
            errs.append(f'diagonal {r["fk"]}')
        segs.append((k, p, q))
        for t, (x, y, w, h) in pos.items():
            lo_x, hi_x, lo_y, hi_y = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
            if lo_x < x + w and hi_x > x and lo_y < y + h and hi_y > y:
                errs.append(f'line through table {t}: {r["parent"]}->{r["child"]}.{r["fk"]}')
for (i, p1, q1), (j, p2, q2) in itertools.combinations(segs, 2):
    if i == j:
        continue
    if p1[1] == q1[1] == p2[1] == q2[1]:
        a, b = sorted((p1[0], q1[0])); c, d = sorted((p2[0], q2[0]))
        if min(b, d) - max(a, c) > 0: errs.append(f'H overlap {i} {j}')
    if p1[0] == q1[0] == p2[0] == q2[0]:
        a, b = sorted((p1[1], q1[1])); c, d = sorted((p2[1], q2[1]))
        if min(b, d) - max(a, c) > 0: errs.append(f'V overlap {i} {j}')
crossings = 0
for (i, p1, q1), (j, p2, q2) in itertools.combinations(segs, 2):
    if i == j: continue
    h, v = ((p1, q1), (p2, q2)) if p1[1] == q1[1] else ((p2, q2), (p1, q1))
    if h[0][1] != h[1][1] or v[0][0] != v[1][0]: continue
    if min(h[0][0], h[1][0]) < v[0][0] < max(h[0][0], h[1][0]) and min(v[0][1], v[1][1]) < h[0][1] < max(v[0][1], v[1][1]):
        crossings += 1
print(info, 'crossings', crossings)
print('ERRORS' if errs else 'OK', errs[:20])
