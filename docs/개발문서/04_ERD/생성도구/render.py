"""CellSure ERD renderer: Barker notation, orthogonal non-overlapping routes.

Usage: ./build.sh  (renders, self-checks, then writes PNG/SVG next to CellSure_ERD)
Reads the first Mermaid erDiagram block (full ERD) as the single source of truth.
"""
import heapq
import os
import re
import sys
from html import escape

from PIL import ImageFont

# Pretendard for text measurement; override with ERD_FONT_DIR
FONT_DIR = os.environ.get('ERD_FONT_DIR', os.path.expanduser('~/Library/Fonts/'))
F_REG = ImageFont.truetype(FONT_DIR + 'Pretendard-Regular.otf', 13)
F_BOLD = ImageFont.truetype(FONT_DIR + 'Pretendard-Bold.otf', 15)
F_SMALL = ImageFont.truetype(FONT_DIR + 'Pretendard-Regular.otf', 12)

STEP = 10            # routing grid (px)
ROW_H = 20
HEAD_H = 50
PAD_X = 12
STUB = 30            # straight segment out of the table border
CLEAR = 10           # routing clearance around tables
BEND_COST = 5
CROSS_COST = 4
SELF_LOOP_MIN = 60

ACTOR_TABLE = 'app_users'
ACTOR_KEEP = {('app_users', 'organization_members')}   # business relation, not an actor stamp

PHASE = {**{t: 'MVP-1' for t in (
    'organizations app_users organization_members templates template_revisions reference_codes '
    'ledgers file_assets document_versions parse_runs version_sheets data_rows cell_values '
    'cell_contributions parse_issues review_events audit_events').split()},
    **{t: 'MVP-2' for t in (
        'gap_policies collection_cycles cycle_targets gap_comparisons gap_cells gap_reasons '
        'reason_revisions reason_gaps review_reasons adjustment_sets adjustment_items scenarios '
        'scenario_versions notifications').split()},
    'search_documents': '고도화'}

# 기획서 M8-7: 실명, 숫자 데이터, 조직, 소명 내용 등 문서 관련 내용
ENCRYPTED = set('''app_user_email app_user_display_name organization_name file_asset_original_name
document_version_upload_comment data_row_calculation_basis cell_value_normalized_value cell_value_raw_value
gap_cell_delta_value gap_cell_delta_rate reason_revision_content review_event_review_comment
adjustment_item_amount adjustment_item_reason'''.split())

AREA_COLOR = {
    '사용자와 권한': '#EEF2FF', '양식과 버전': '#ECFDF5', '파싱과 정규값': '#FFF7ED',
    '회차와 갭': '#FEF2F2', '소명과 승인': '#F5F3FF', '집계와 시나리오': '#F0F9FF', '운영과 검색': '#F8FAFC'}
AREA_EDGE = {
    '사용자와 권한': '#6366F1', '양식과 버전': '#10B981', '파싱과 정규값': '#F59E0B',
    '회차와 갭': '#EF4444', '소명과 승인': '#8B5CF6', '집계와 시나리오': '#0EA5E9', '운영과 검색': '#64748B'}

# bands (top→bottom) > areas (left→right) > columns > tables (top→bottom): workflow order
LAYOUT = [
    [('사용자와 권한', [['organizations', 'organization_members', 'app_users']]),
     ('양식과 버전', [['templates', 'template_revisions', 'reference_codes'],
                    ['file_assets', 'ledgers'], ['document_versions']])],
    [('파싱과 정규값', [['parse_runs', 'version_sheets', 'parse_issues'],
                     ['data_rows', 'cell_values', 'cell_contributions']]),
     ('회차와 갭', [['gap_policies', 'collection_cycles', 'cycle_targets'],
                  ['gap_comparisons', 'gap_cells']]),
     ('소명과 승인', [['gap_reasons', 'reason_revisions', 'reason_gaps'],
                   ['review_events', 'review_reasons']])],
    [('집계와 시나리오', [['adjustment_sets', 'adjustment_items'], ['scenarios', 'scenario_versions']]),
     ('운영과 검색', [['notifications', 'audit_events'], ['search_documents']])],
]
COL_GAP, ROW_GAP, AREA_GAP, BAND_GAP = 150, 90, 190, 170
AREA_PAD, AREA_TITLE = 40, 34
MARGIN = 80
LEGEND_W, LEGEND_H = 600, 300


def text_w(s, font=F_REG):
    return font.getlength(s)


def snap(v):
    return int(-(-v // STEP) * STEP)


# ---------------------------------------------------------------- parsing
def parse(path):
    lines = open(path, encoding='utf-8').read().split('\n')
    start = lines.index('```mermaid') + 1
    end = lines.index('```', start)
    ents, rels, cur = {}, [], None
    for line in lines[start:end]:
        m = re.match(r'\s+([a-z_]+) \{$', line)
        if m:
            cur = m.group(1)
            ents[cur] = []
            continue
        if cur and line.strip() == '}':
            cur = None
            continue
        if cur:
            m = re.match(r'\s+(\w+) (\w+)((?: (?:PK|FK|UK))*) "(.*)"$', line)
            if not m:
                raise ValueError(f'unparsed column line: {line!r}')
            typ, name, keys, desc = m.groups()
            ents[cur].append({'type': typ, 'name': name, 'keys': keys.split(), 'desc': desc})
            continue
        m = re.match(r'\s+([a-z_]+) (\|\||\|o)\.\.o\{ ([a-z_]+) : "(\w+)"$', line)
        if m:
            parent, pcard, child, fk = m.groups()
            rels.append({'parent': parent, 'child': child, 'fk': fk, 'mandatory': pcard == '||'})
        elif line.strip() and not line.strip().startswith(('erDiagram', 'direction')):
            raise ValueError(f'unparsed line: {line!r}')
    return ents, rels


def logical_names(path):
    text = open(path, encoding='utf-8').read()
    return dict(re.findall(r'^\| `([a-z_]+)` \| ([^|]+?) \|', text, re.M))


# ---------------------------------------------------------------- geometry
def marker(col):
    if 'PK' in col['keys']:
        return '#'
    return 'o' if 'NULL' in col['desc'] else '*'


def table_size(name, cols, logical):
    name_w = max(text_w(c['name']) for c in cols)
    type_w = max(text_w(c['type'], F_SMALL) for c in cols)
    tag_w = max(text_w(' '.join(c['keys']), F_SMALL) for c in cols) + 22
    body = PAD_X + 14 + name_w + 16 + type_w + 12 + tag_w + PAD_X
    head = PAD_X + text_w(name, F_BOLD) + 10 + text_w(logical, F_SMALL) + 60 + PAD_X
    return snap(max(body, head)), snap(HEAD_H + ROW_H * len(cols) + 10)


def place(ents, logical):
    size = {t: table_size(t, ents[t], logical.get(t, '')) for t in ents}
    pos, areas = {}, []
    y = MARGIN + 60
    for band in LAYOUT:
        x = MARGIN
        band_bottom = y
        band_areas = []
        for area, columns in band:
            ax0 = x
            x += AREA_PAD
            ty0 = y + AREA_PAD + AREA_TITLE
            for column in columns:
                cy = ty0
                cw = max(size[t][0] for t in column)
                for t in column:
                    pos[t] = (snap(x), snap(cy), size[t][0], size[t][1])
                    cy = snap(cy + size[t][1] + ROW_GAP)
                band_bottom = max(band_bottom, cy - ROW_GAP + AREA_PAD)
                x = snap(x + cw + COL_GAP)
            x = x - COL_GAP + AREA_PAD
            band_areas.append([area, ax0, y, x, None])
            x = snap(x + AREA_GAP)
        for a in band_areas:
            a[4] = snap(band_bottom)
        areas += band_areas
        y = snap(band_bottom + BAND_GAP)
    missing = set(ents) - set(pos)
    if missing:
        raise ValueError(f'tables missing from LAYOUT: {missing}')
    return pos, areas


# ---------------------------------------------------------------- routing
H, V = 0, 1
DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]


class Router:
    def __init__(self, width, height):
        self.gw, self.gh = width // STEP + 1, height // STEP + 1
        self.blocked = bytearray(self.gw * self.gh)
        self.used = [bytearray(self.gw * self.gh), bytearray(self.gw * self.gh)]
        self.taken_ports = set()

    def idx(self, x, y):
        return y * self.gw + x

    def block_rect(self, x0, y0, x1, y1):
        for gx in range(max(0, int(x0) // STEP), min(self.gw, int(x1) // STEP + 1)):
            for gy in range(max(0, int(y0) // STEP), min(self.gh, int(y1) // STEP + 1)):
                self.blocked[self.idx(gx, gy)] = 1

    def free(self, gx, gy):
        return 0 <= gx < self.gw and 0 <= gy < self.gh and not self.blocked[self.idx(gx, gy)]

    def stub_ok(self, cells):
        return all(self.free(*c) and not self.used[H][self.idx(*c)] and not self.used[V][self.idx(*c)]
                   for c in cells)

    def ports(self, rect, rows=None):
        """Candidate attachment points: (border_pt, stub_end_cell, outward_dir, stub_cells)."""
        x, y, w, h = rect
        cand = []
        if rows is not None:
            for ry in rows:
                cand += [((x, ry), (-1, 0)), ((x + w, ry), (1, 0))]
        else:
            for py in range(y + 20, y + h - 19, STEP):
                cand += [((x, py), (-1, 0)), ((x + w, py), (1, 0))]
            for px in range(x + 30, x + w - 29, STEP):
                cand += [((px, y), (0, -1)), ((px, y + h), (0, 1))]
        out = []
        for (bx, by), (dx, dy) in cand:
            g0 = (bx // STEP, by // STEP)
            if g0 in self.taken_ports:
                continue
            cells = [(g0[0] + dx * k, g0[1] + dy * k) for k in range(2, STUB // STEP + 1)]
            if self.stub_ok(cells):
                out.append(((bx, by), cells[-1], (dx, dy), cells))
        return out

    def route(self, src_ports, dst_ports, dst_rect):
        goal = {p[1]: p for p in dst_ports}
        x, y, w, h = dst_rect
        gx0, gy0, gx1, gy1 = x // STEP, y // STEP, (x + w) // STEP, (y + h) // STEP

        def heur(c):
            return max(gx0 - c[0], 0, c[0] - gx1) + max(gy0 - c[1], 0, c[1] - gy1)

        pq, best, prev, origin = [], {}, {}, {}
        for sp in src_ports:
            state = (sp[1], sp[2])
            best[state] = 0
            prev[state] = None
            origin[state] = sp
            heapq.heappush(pq, (heur(sp[1]), 0, state))
        while pq:
            _, cost, state = heapq.heappop(pq)
            if best.get(state, 1e18) < cost:
                continue
            cell, d = state
            if cell in goal:
                gp = goal[cell]
                if d != gp[2]:          # must not arrive heading away from the table
                    s = state
                    while prev[s] is not None:
                        s = prev[s]
                    return self._commit(state, prev, origin[s], gp)
            for nd in DIRS:
                if nd == (-d[0], -d[1]):
                    continue
                nc = (cell[0] + nd[0], cell[1] + nd[1])
                if not self.free(*nc):
                    continue
                i = self.idx(*nc)
                axis = H if nd[1] == 0 else V
                if self.used[axis][i]:
                    continue
                step = 1
                if nd != d:
                    ci = self.idx(*cell)
                    if self.used[H][ci] or self.used[V][ci]:
                        continue   # never bend on another line's cell
                    step += BEND_COST
                if self.used[1 - axis][i]:
                    step += CROSS_COST
                ns = (nc, nd)
                if cost + step < best.get(ns, 1e18):
                    best[ns] = cost + step
                    prev[ns] = state
                    heapq.heappush(pq, (cost + step + heur(nc), cost + step, ns))
        return None

    def _commit(self, state, prev, sp, gp):
        cells, s = [], state
        while s is not None:
            cells.append(s[0])
            s = prev[s]
        cells.reverse()
        g = lambda p: (p[0][0] // STEP, p[0][1] // STEP)
        sb = [(g(sp)[0] + sp[2][0], g(sp)[1] + sp[2][1])]
        gb = [(g(gp)[0] + gp[2][0], g(gp)[1] + gp[2][1])]
        full = [g(sp)] + sb + sp[3] + cells[1:] + list(reversed(gp[3]))[1:] + gb + [g(gp)]
        bends = set()
        for a, b, c in zip(full, full[1:], full[2:]):
            if (a[0] - b[0], a[1] - b[1]) != (b[0] - c[0], b[1] - c[1]):
                bends.add(b)
        for a, b in zip(full, full[1:]):
            axis = H if a[1] == b[1] else V
            for c in (a, b):
                if 0 <= c[0] < self.gw and 0 <= c[1] < self.gh:
                    self.used[axis][self.idx(*c)] = 1
        for c in sp[3] + gp[3] + list(bends):
            self.used[H][self.idx(*c)] = self.used[V][self.idx(*c)] = 1
        for p in (sp, gp):
            dx, dy = p[2]
            for k in (-1, 0, 1):
                self.taken_ports.add((g(p)[0] + k * abs(dy), g(p)[1] + k * abs(dx)))
        return simplify([(c[0] * STEP, c[1] * STEP) for c in full])


def simplify(pts):
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        if (a[0] == b[0] == c[0]) or (a[1] == b[1] == c[1]):
            continue
        out.append(b)
    out.append(pts[-1])
    return out


# ---------------------------------------------------------------- svg
def split_half(pts):
    segs = list(zip(pts, pts[1:]))
    total = sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in segs)
    half, acc = total / 2, 0
    for i, (a, b) in enumerate(segs):
        ln = abs(b[0] - a[0]) + abs(b[1] - a[1])
        if acc + ln >= half:
            t = (half - acc) / ln
            m = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            return pts[:i + 1] + [m], [m] + pts[i + 1:]
        acc += ln
    return pts, pts[-1:]


def poly(pts, **attrs):
    a = ' '.join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<polyline points="{" ".join(f"{x:g},{y:g}" for x, y in pts)}" fill="none" {a}/>'


def crow_foot(pt, outward):
    (x, y), (dx, dy) = pt, outward
    tip = (x + dx * 16, y + dy * 16)
    toes = [(x + dy * 8, y + dx * 8), (x, y), (x - dy * 8, y - dx * 8)]
    return ''.join(f'<line x1="{tip[0]}" y1="{tip[1]}" x2="{tx}" y2="{ty}" stroke="#334155" stroke-width="1.6"/>'
                   for tx, ty in toes)


def render_table(name, rect, cols, logical, edge_color):
    x, y, w, h = rect
    s = [f'<g><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#fff" stroke="{edge_color}" stroke-width="1.6"/>',
         f'<path d="M{x},{y + 12} a12,12 0 0 1 12,-12 h{w - 24} a12,12 0 0 1 12,12 v{HEAD_H - 12} h{-w} z" '
         f'fill="{edge_color}" fill-opacity="0.14"/>',
         f'<line x1="{x}" y1="{y + HEAD_H}" x2="{x + w}" y2="{y + HEAD_H}" stroke="{edge_color}" stroke-opacity="0.5"/>',
         f'<text x="{x + PAD_X}" y="{y + 22}" class="tn">{escape(name)}</text>',
         f'<text x="{x + PAD_X}" y="{y + 40}" class="ln">{escape(logical)}</text>']
    ph = PHASE[name]
    pw = text_w(ph, F_SMALL) + 14
    fill = {'MVP-1': '#1D4ED8', 'MVP-2': '#B45309', '고도화': '#7C3AED'}[ph]
    s.append(f'<rect x="{x + w - PAD_X - pw}" y="{y + 10}" width="{pw}" height="18" rx="9" fill="{fill}"/>'
             f'<text x="{x + w - PAD_X - pw / 2}" y="{y + 23}" class="ph" text-anchor="middle">{ph}</text>')
    name_w = max(text_w(c['name']) for c in cols)
    type_x = x + PAD_X + 14 + name_w + 16
    for i, c in enumerate(cols):
        cy = y + HEAD_H + ROW_H * i + ROW_H / 2 + 5
        mk = marker(c)
        cls = 'pk' if mk == '#' else 'cn'
        s.append(f'<text x="{x + PAD_X}" y="{cy}" class="mk">{mk}</text>'
                 f'<text x="{x + PAD_X + 14}" y="{cy}" class="{cls}">{escape(c["name"])}</text>'
                 f'<text x="{type_x}" y="{cy}" class="ty">{escape(c["type"])}</text>')
        tx = x + w - PAD_X
        if c['name'] in ENCRYPTED:
            s.append(f'<text x="{tx}" y="{cy}" class="tg" text-anchor="end">🔒</text>')
        if c['keys']:
            s.append(f'<text x="{tx - 22}" y="{cy}" class="tg" text-anchor="end">{" ".join(c["keys"])}</text>')
    s.append('</g>')
    return ''.join(s)


ACTOR_OMITTED = 0


def legend(x, y):
    s = [f'<g><rect x="{x}" y="{y}" width="{LEGEND_W}" height="{LEGEND_H}" rx="12" fill="#fff" stroke="#94A3B8"/>',
         f'<text x="{x + 20}" y="{y + 32}" class="tn">범례 · 바커(Barker) 표기법</text>']
    ly = y + 66
    s.append(f'<rect x="{x + 150}" y="{ly - 16}" width="12" height="32" fill="#E2E8F0" stroke="#94A3B8"/>')
    s.append(poly([(x + 20, ly), (x + 85, ly)], stroke='#334155', stroke_width=1.6, stroke_dasharray='6 4'))
    s.append(poly([(x + 85, ly), (x + 150, ly)], stroke='#334155', stroke_width=1.6))
    s.append(crow_foot((x + 150, ly), (-1, 0)))
    s.append(f'<text x="{x + 178}" y="{ly - 4}" class="cn">테이블에 붙은 쪽 반이 실선이면 필수(반드시),</text>')
    s.append(f'<text x="{x + 178}" y="{ly + 16}" class="cn">점선이면 선택(~일 수 있다). 까마귀 발 쪽이 여러 건</text>')
    rows = [
        '#  식별자(PK)    *  필수 값    o  선택 값(NULL 허용)',
        'FK 참조 키 · UK 유일 키 · 🔒 암호화 대상(기획서 M8-7, 방식은 Q-I3 미결)',
        'MVP-1 적재·조회 · MVP-2 자동화 워크플로 · 고도화 중간점검 이후(기획서 11.1)',
        '선이 교차하는 곳은 연결점이 아니다(위에 그린 선이 흰 틈을 두고 지나감)',
        f'행위자 FK {ACTOR_OMITTED}개(app_user_id, *_by_app_user_id)는 app_users를 참조하며',
        '관계선을 생략했다. 조직 담당 배정(organization_members)만 그렸다',
    ]
    for i, r in enumerate(rows):
        s.append(f'<text x="{x + 20}" y="{y + 118 + i * 28}" class="cn">{escape(r)}</text>')
    s.append('</g>')
    return ''.join(s)


def build(src, out_svg):
    ents, rels = parse(src)
    logical = logical_names(src)
    pos, areas = place(ents, logical)
    width = max(a[3] for a in areas) + MARGIN
    last = [a for a in areas if a[2] == max(b[2] for b in areas)]
    lg_x = width - MARGIN - LEGEND_W
    if lg_x >= max(a[3] for a in last) + 60:
        lg_y = last[0][2]
    else:
        lg_y = max(a[4] for a in areas) + 40
    height = max(max(a[4] for a in areas), lg_y + LEGEND_H) + MARGIN
    area_of = {t: area for band in LAYOUT for area, cols in band for col in cols for t in col}

    drawn = [r for r in rels if r['parent'] != ACTOR_TABLE or (r['parent'], r['child']) in ACTOR_KEEP]
    global ACTOR_OMITTED
    ACTOR_OMITTED = len(rels) - len(drawn)

    def dist(r):
        a, b = pos[r['parent']], pos[r['child']]
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    def blocked_router():
        rt = Router(width, height)
        for name, ax0, ay0, ax1, ay1 in areas:
            rt.block_rect(ax0, ay0, ax0 + text_w(name, F_BOLD) * 1.4 + 60, ay0 + AREA_TITLE + 6)
        for x, y, w, h in pos.values():
            rt.block_rect(x - CLEAR, y - CLEAR, x + w + CLEAR, y + h + CLEAR)
        rt.block_rect(lg_x - CLEAR, lg_y - CLEAR, lg_x + LEGEND_W + CLEAR, lg_y + LEGEND_H + CLEAR)
        rt.block_rect(0, 0, width, MARGIN + 30)
        return rt

    order = sorted(drawn, key=dist)
    for _attempt in range(8):           # rip-up and retry: failed edges go first next time
        router = blocked_router()
        routes, failed = [], []
        for r in order:
            crect = pos[r['child']]
            fk_i = [c['name'] for c in ents[r['child']]].index(r['fk'])
            row_y = crect[1] + HEAD_H + ROW_H * fk_i + ROW_H // 2
            src = router.ports(crect, rows=[row_y])
            dst = router.ports(pos[r['parent']])
            if r['parent'] == r['child']:
                # pig's ear: keep the loop wide enough to read (same side needs 60px+ apart)
                dst = [p for p in dst if p[2][1] != 0 or abs(p[0][1] - row_y) >= SELF_LOOP_MIN]
            path = router.route(src, dst, pos[r['parent']]) if src and dst else None
            if path is None:
                failed.append(r)
            else:
                routes.append((r, path))
        if not failed:
            break
        order = failed + [r for r in order if r not in failed]
    if failed:
        raise RuntimeError('unrouted: ' + ', '.join(f"{f['parent']}->{f['child']}.{f['fk']}" for f in failed))

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           '<style>text{font-family:Pretendard,"Apple SD Gothic Neo",sans-serif}'
           '.tn{font-size:15px;font-weight:700;fill:#0F172A}.ln{font-size:12px;fill:#475569}'
           '.cn{font-size:13px;fill:#1E293B}.pk{font-size:13px;fill:#0F172A;font-weight:700}'
           '.ty{font-size:12px;fill:#64748B}.tg{font-size:11px;fill:#64748B;font-weight:600}'
           '.mk{font-size:13px;fill:#0F172A;font-weight:700;font-family:Menlo,monospace}'
           '.ph{font-size:11px;fill:#fff;font-weight:700}.at{font-size:20px;font-weight:700}'
           '.tt{font-size:30px;font-weight:800;fill:#0F172A}.st{font-size:15px;fill:#475569}</style>',
           f'<rect width="{width}" height="{height}" fill="#fff"/>',
           f'<text x="{MARGIN}" y="{MARGIN + 10}" class="tt">CellSure ERD</text>',
           f'<text x="{MARGIN + 210}" y="{MARGIN + 8}" class="st">바커 표기법 · 테이블 {len(ents)}개 · 관계 {len(rels)}개'
           f'(그림 {len(drawn)}개, 행위자 관계 {len(rels) - len(drawn)}개 생략) · 기획서 11/6 기준 · 2026-11-07 · 외부 공유 금지</text>']
    for i, (name, ax0, ay0, ax1, ay1) in enumerate(areas):
        svg.append(f'<rect x="{ax0}" y="{ay0}" width="{ax1 - ax0}" height="{ay1 - ay0}" rx="18" '
                   f'fill="{AREA_COLOR[name]}" stroke="{AREA_EDGE[name]}" stroke-opacity="0.45"/>'
                   f'<text x="{ax0 + 20}" y="{ay0 + 30}" class="at" fill="{AREA_EDGE[name]}">{i + 1}. {escape(name)}</text>')
    for r, path in routes:
        child_half, parent_half = split_half(path)
        svg.append(poly(path, stroke='#fff', stroke_width=7))
        svg.append(poly(child_half, stroke='#334155', stroke_width=1.6,
                        **({} if r['mandatory'] else {'stroke_dasharray': '6 4'})))
        svg.append(poly(parent_half, stroke='#334155', stroke_width=1.6, stroke_dasharray='6 4'))
        (x0, y0), (x1, y1) = path[0], path[1]
        svg.append(crow_foot(path[0], ((x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0))))
    for t, rect in pos.items():
        svg.append(render_table(t, rect, ents[t], logical.get(t, ''), AREA_EDGE[area_of[t]]))
    svg.append(legend(lg_x, lg_y))
    svg.append('</svg>')
    open(out_svg, 'w', encoding='utf-8').write('\n'.join(svg))
    return {'size': (width, height), 'routes': len(routes), 'tables': len(ents), 'rels': len(rels)}, routes, pos


if __name__ == '__main__':
    print(build(sys.argv[1], sys.argv[2])[0])
