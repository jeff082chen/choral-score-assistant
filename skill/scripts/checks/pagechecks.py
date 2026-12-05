"""Page-image checks as functions with one report contract (v2.2).

Each run_<id>(ctx, sel) returns qa.report(...): every object in scope gets an item with a state
(PASS | FLAGGED | SKIPPED | UNAVAILABLE | ERROR | NOT_APPLICABLE) - zero flags no longer hides "not checked".
Checks are read-only; `boxes` returns a proposal that only check.py apply writes (through score.save, with the
base revision checked). Flags are leads, not verdicts: they are resolved by a correction, or by an explicit
resolution (check.py resolve) after looking at the image.
Rules and their status (references/review.md §1b): engraving CONVENTIONS used as evidence, not as theorems.
"""
import os, sys
from collections import defaultdict, Counter
from fractions import Fraction as F
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_HERE, os.path.dirname(_HERE)]
import numpy as np
import music, qa
import headlib as HL
from headlib import head_score, best_x, center_dark, ell

RULES = {'verify': '2.2.0', 'accrules': '2.2.0', 'seconds': '2.2.0', 'hollowcheck': '2.2.0', 'tiecheck': '2.2.0',
         'align': '3.0.0-rc4', 'extraheads': '3.0.0-rc4', 'boxes': '2.2.0', 'sweep': '2.2.0',
         'lyricpos': '3.0.0'}


def in_sel(e, sel):
    if sel.get('parts') and e['part'] not in sel['parts']:
        return False
    m = sel.get('measures')
    return not m or m[0] <= e['measure'] <= m[1]


def events(ctx, sel, notes_only=True):
    for e in ctx.sc['events']:
        if in_sel(e, sel) and not e.get('grace') and (not notes_only or (not e['rest'] and e['notes'])):
            yield e


def where(ctx, e, n=None):
    d = dict(part=e['part'], staff=e['staff'], logical_voice=e.get('lv') or e['voice'], measure=e['measure'],
             number=ctx.sc['measures'][e['measure']]['number'], event=e['id'], page=ctx.page_of(e))
    if n is not None:
        d['note'] = n['id']
        if (n.get('src') or {}).get('bbox'):
            d['bbox'] = n['src']['bbox']
            d['coordinate_space'] = 'page-px'
            if n['src'].get('auto'):
                d['bbox_estimated'] = True
    return d


def geometry(ctx, e, n):
    """-> (pg, st, x, L, sp) or (state, reason)"""
    pg = ctx.page_of(e)
    st = ctx.staff_of(e)
    if st is None:
        return ('UNAVAILABLE', 'no staff layout for this bar (OMR layout missing)')
    if ctx.page(pg) is None:
        return ('UNAVAILABLE', f'page image p-{pg:03d}.png missing or unreadable')
    bb = (n.get('src') or {}).get('bbox')
    if not bb:
        return ('SKIPPED', 'note has no notehead box (not linked): look for it on the page, then boxes/correction')
    x = bb[0] + bb[2] / 2
    L = ctx.local_lines(pg, st, x)
    sp = (L[4] - L[0]) / 4
    if not 4 <= sp <= 200:
        return ('ERROR', f'implausible staff space {sp:.1f}px')
    return pg, st, x, L, sp


# ----------------------------------------------------------------------------- verify
def run_verify(ctx, sel):
    """head at the pitch's staff position (and not one step off), hollow/filled vs written value, augmentation
    dots, accidental expected vs ink left of the head"""
    items = []
    allb = defaultdict(list)
    for e_ in ctx.sc['events']:
        for n_ in e_['notes']:
            if (n_.get('src') or {}).get('bbox'):
                allb[n_['src'].get('page')].append(n_)
    state = {}
    evs = sorted(events(ctx, sel), key=lambda e: (e['part'], e['staff'], e['measure'], F(e['onset'])))
    for e in evs:
        key = ctx.sc and music.key_accidentals(__import__('score').attr_at(ctx.sc, e['part'], e['staff'], e['measure'], e['onset'], 'key'))
        for n in e['notes']:
            w = where(ctx, e, n)
            g = geometry(ctx, e, n)
            if len(g) == 2:
                items.append(qa.item('verify', g[0], reason=g[1], must_resolve=g[0] != 'ERROR', **w))
                continue
            pg, st, x, L, sp = g
            nl = ctx.nolines(pg, sp)
            pos = ctx.written_pos(e, n)
            y = L[4] - pos * sp / 2
            s_exp, xb = best_x(nl, x, y, sp)
            nb = {dp: best_x(nl, x, L[4] - (pos + dp) * sp / 2, sp)[0] for dp in (-2, -1, 1, 2)}
            hollow = HL.hollow_expected(e)
            thr = 0.18 if hollow else 0.5
            flags = []
            if s_exp < thr:
                better = [dp for dp, v in nb.items() if v > max(s_exp + 0.2, thr)]
                flags.append(('NOHEAD', f'no head at {music.pitch_str(n["step"], n["alter"], n["octave"])} (pos {pos})'
                              + (f'; ink at pos {pos + better[0]:+d}?' if better else ''), True))
            else:
                # a head one step off still covers most of the expected ellipse, so the presence test alone
                # passes it; compare with the neighbouring positions (v2.2 mutation test: 9 of 20 one-step
                # pitch errors on filled heads went unflagged). Positions held by other heads of the staff at
                # this onset (chords, seconds, a second voice) are not evidence against this one.
                if not hollow:
                    occ = {ctx.written_pos(e2, m2) for e2 in ctx.sc['events'] if e2['part'] == e['part']
                           and e2['staff'] == e['staff'] and e2['measure'] == e['measure'] and e2['onset'] == e['onset']
                           for m2 in e2['notes'] if m2 is not n}
                    off = [dp for dp in (-1, 1) if pos + dp not in occ and nb[dp] > s_exp + 0.15 and nb[dp] > 0.8]
                    if off:
                        flags.append(('HEAD-off-by-step', f'the head fits pos {pos + off[0]:+d} better than '
                                      f'{music.pitch_str(n["step"], n["alter"], n["octave"])} (pos {pos})', True))
                cd = center_dark(nl, xb, y, sp)
                if hollow and cd > 0.85 and s_exp > 0.7:
                    flags.append(('FILLED-but-hollow-value', f'written {HL.written_label(e)} but the head looks filled', True))
                # open head on a line: the line through the middle made it look filled (v2.2 mutation test);
                # the ring score leaves line rows out
                if not hollow and (cd < 0.25 or ring(ctx.page(pg)['b'], xb, y, sp, L, ctx.line_thickness(pg)) > 0.42):
                    flags.append(('HOLLOW-but-filled-value', f'written {HL.written_label(e)} but the head looks open', True))
                nd = HL.dots_of(e)
                if nd and n.get('tie') not in ('stop', 'continue'):
                    hx = xb + 0.62 * sp
                    dy = 0 if pos % 2 == 1 else -0.5 * sp           # dots of line notes sit in the space above
                    bw = ctx.page(pg)['b']
                    y0, y1 = int(y + dy - 0.22 * sp), int(y + dy + 0.22 * sp) + 1
                    x0_, x1_ = int(hx + 0.15 * sp), int(hx + (2.8 if len(e['notes']) > 1 else 1.7) * sp)
                    win = bw[max(0, y0):max(0, y1), max(0, x0_):max(0, x1_)]
                    if win.size and win.sum() < 0.06 * sp * sp:
                        flags.append(('NO-DOT', f'{nd} dot(s) in the data, none printed right of the head', True))
            # accidental expectation (bar state per staff position; ties continue without setting it)
            k = (e['part'], e['staff'], e['measure'], pos)
            cur = state.get(k)
            default = key.get(n['step'], 0)
            tiec = n.get('tie') in ('stop', 'continue')
            need = (not tiec) and n['alter'] != (cur if cur is not None else default)
            if not tiec:
                state[k] = n['alter']
            x_l = xb - 0.62 * sp
            AW = 2.8 if len(e['notes']) > 1 else 1.5
            y0, x0_ = int(y - 1.3 * sp), int(x_l - AW * sp)
            if y0 >= 0 and x0_ >= 0:
                win = nl[y0:int(y + 1.0 * sp), x0_:int(x_l - 0.12 * sp)].copy()
                for m2 in e['notes']:
                    b2 = (m2.get('src') or {}).get('bbox')
                    if b2 and m2 is not n:
                        yy0 = int(b2[1] - y0); xx0 = int(b2[0] - x0_)
                        win[max(0, yy0):max(0, yy0 + int(b2[3])), max(0, xx0):max(0, xx0 + int(b2[2]))] = 0
                ink = float(win.mean()) if win.size else 0.0
                if need and ink < 0.07:
                    flags.append(('ACC-expected-no-ink', f'alter {n["alter"]:+d} needs a printed accidental; no ink left of the head', True))
                if not need and not tiec and ink > 0.25 and n.get('printed') is None:
                    nbacc = any(m2 is not n and m2['alter'] != 0 and abs(ctx.written_pos(e, m2) - pos) <= 2 for m2 in e['notes'])
                    if not nbacc:
                        flags.append(('INK-left-no-acc', 'ink left of the head where no accidental is expected '
                                      '(courtesy accidental? missed accidental? other symbol?)', False))
            if flags:
                for kind, msg, must in flags:
                    items.append(qa.item('verify', 'FLAGGED', kind=kind, reason=msg, must_resolve=must,
                                         score=round(s_exp, 2), observed=dict(x=round(xb), y=round(y)), **w))
            else:
                items.append(qa.item('verify', 'PASS', score=round(s_exp, 2), **w))
    return qa.report('verify', RULES['verify'], ctx.sc, items, scope=_scope(sel))


def _scope(sel):
    return dict(parts=sorted(sel['parts']) if sel.get('parts') else 'all', measures=list(sel['measures']) if sel.get('measures') else 'all')


# ----------------------------------------------------------------------------- hollow heads (ring template)
def ring(B, x, y, sp, L, lt=3):
    a, b = 0.66 * sp, 0.47 * sp
    h = max(1, (lt + 1) // 2)
    x0, y0 = int(x - a - 2), int(y - b - 2); x1, y1 = int(x + a + 3), int(y + b + 3)
    if x0 < 0 or y0 < 0:
        return 0.0
    W = B[y0:y1, x0:x1].astype(np.float32).copy()
    if W.size == 0:
        return 0.0
    for ly_ in [L[0] - k * sp for k in (5, 4, 3, 2, 1)] + list(L) + [L[4] + k * sp for k in (1, 2, 3, 4, 5)]:
        r = int(round(ly_ - y0))
        if 0 <= r < W.shape[0]:
            for rr in range(max(0, r - h), min(W.shape[0], r + h + 1)):
                up = W[max(0, rr - h - 2):max(0, r - h)].sum(0); dn = W[min(W.shape[0], r + h + 1):r + h + 3].sum(0)
                W[rr] = np.where((up == 0) & (dn == 0), 0, W[rr])
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = ((xx - x) / a) ** 2 + ((yy - y) / b) ** 2
    # staff-line rows say nothing about the head: inside an open head sitting on a line the line is still
    # visible and looked like a filled interior (v2.2 try-and-error: 11 of 11 'off by step' flags were open
    # heads on a line). Leave those rows out of both regions.
    online = np.zeros(W.shape, bool)
    for ly_ in [L[0] - k * sp for k in (5, 4, 3, 2, 1)] + list(L) + [L[4] + k * sp for k in (1, 2, 3, 4, 5)]:
        r = int(round(ly_ - y0))
        online[max(0, r - h - 1):max(0, min(W.shape[0], r + h + 2))] = True
    ann = (d <= 1.0) & (d >= 0.45) & ~online; inn = (d < 0.22) & ~online
    return float(W[ann].mean() - W[inn].mean()) if inn.sum() >= 3 and ann.sum() >= 6 else 0.0


def run_hollowcheck(ctx, sel):
    items = []
    for e in events(ctx, sel):
        for n in e['notes']:
            w = where(ctx, e, n)
            if not HL.hollow_expected(e):
                items.append(qa.item('hollowcheck', 'NOT_APPLICABLE', reason='filled value', **w))
                continue
            g = geometry(ctx, e, n)
            if len(g) == 2:
                items.append(qa.item('hollowcheck', g[0], reason=g[1], **w))
                continue
            pg, st, x, L, sp = g
            B = ctx.page(pg)['b']
            pos = ctx.written_pos(e, n)
            lt = ctx.line_thickness(pg)
            best = lambda dp: max((ring(B, x + dx, L[4] - (pos + dp) * sp / 2, sp, L, lt), x + dx) for dx in np.arange(-0.9 * sp, 0.91 * sp, 2))
            s = {dp: best(dp) for dp in (-1, 0, 1)}
            s0, nb = s[0][0], max(s[-1][0], s[1][0])
            if s0 < 0.3 and nb > s0 + 0.08:
                items.append(qa.item('hollowcheck', 'FLAGGED', kind='HOLLOW-off-by-step', must_resolve=True,
                                     reason=f'ring fits better one step {"up" if s[1][0] > s[-1][0] else "down"}',
                                     score=round(s0, 2), **w))
            elif s0 < 0.2:
                items.append(qa.item('hollowcheck', 'FLAGGED', kind='HOLLOW-weak', must_resolve=False,
                                     reason='no clear ring at the position', score=round(s0, 2), **w))
            else:
                items.append(qa.item('hollowcheck', 'PASS', score=round(s0, 2), **w))
    return qa.report('hollowcheck', RULES['hollowcheck'], ctx.sc, items, scope=_scope(sel))


# ----------------------------------------------------------------------------- seconds / displaced heads
def acc_expected(ctx, e, n):
    """True when the note carries a printed accidental: printed in the data, or its alteration differs from the
    bar's running state (key signature, earlier accidentals at that staff position; ties carry over)"""
    if n.get('printed') is not None:
        return True
    if n.get('tie') in ('stop', 'continue'):
        return False
    import score as SC_
    key = music.key_accidentals(SC_.attr_at(ctx.sc, e['part'], e['staff'], e['measure'], e['onset'], 'key'))
    pos = ctx.written_pos(e, n)
    cur = None
    for e2 in sorted((x for x in ctx.sc['events'] if x['part'] == e['part'] and x['staff'] == e['staff']
                      and x['measure'] == e['measure'] and not x['rest'] and F(x['onset']) < F(e['onset'])),
                     key=lambda x: F(x['onset'])):
        for n2 in e2['notes']:
            if ctx.written_pos(e2, n2) == pos and n2.get('tie') not in ('stop', 'continue'):
                cur = n2['alter']
    return n['alter'] != (cur if cur is not None else key.get(n['step'], 0))


def run_seconds(ctx, sel):
    """a head one step above/below a note, one head-width left/right, that no note accounts for (a displaced
    second the reading missed). Both stem directions and sides are searched; it is a candidate, never an add."""
    items = []
    boxes = defaultdict(list)
    for e in ctx.sc['events']:
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b:
                boxes[n['src'].get('page')].append((b[0] + b[2] / 2, b[1] + b[3] / 2))
    seen = []
    for e in events(ctx, sel):
        poss = {ctx.written_pos(e, n) for n in e['notes']}
        for n in e['notes']:
            w = where(ctx, e, n)
            g = geometry(ctx, e, n)
            if len(g) == 2:
                items.append(qa.item('seconds', g[0], reason=g[1], **w))
                continue
            pg, st, x, L, sp = g
            nl = ctx.nolines(pg, sp)
            pos = ctx.written_pos(e, n)
            hollow = HL.hollow_expected(e)
            found = None
            # an accidental sits where a left-displaced second would (v2.2: every flag on this score was one)
            sides = (1.15 * sp,) if any(acc_expected(ctx, e, m2) for m2 in e['notes']) else (-1.15 * sp, 1.15 * sp)
            for dp in (-1, 1):
                if pos + dp in poss:
                    continue
                for dx in sides:
                    xx = x + dx; y = L[4] - (pos + dp) * sp / 2
                    if any(abs(px - xx) < 0.7 * sp and abs(py - y) < 0.6 * sp for px, py in boxes.get(pg, [])):
                        continue
                    s_, xb = best_x(nl, xx, y, sp, r=0.35)
                    # an accidental's strokes run on above AND below a head's height; a head's do not
                    # (v2.2 try-and-error: all 15 flags on this score were naturals/sharps left of open heads)
                    xi0, xi1 = int(xb - 0.35 * sp), int(xb + 0.35 * sp) + 1
                    ab = nl[max(0, int(y - 1.0 * sp)):max(0, int(y - 0.62 * sp)), max(0, xi0):xi1]
                    be = nl[int(y + 0.62 * sp):int(y + 1.0 * sp), max(0, xi0):xi1]
                    if ab.size and be.size and ab.any(1).mean() > 0.6 and be.any(1).mean() > 0.6:
                        continue
                    if s_ >= (0.45 if hollow else 0.7) and not any(p == pg and abs(xb - a) < 10 and abs(y - b) < 8 for p, a, b in seen):
                        found = (pos + dp, xb, y, s_)
                        seen.append((pg, xb, y))
            if found:
                items.append(qa.item('seconds', 'FLAGGED', kind='UNCLAIMED-HEAD-AT-SECOND', must_resolve=True,
                                     reason=f'head-like ink at pos {found[0]} beside the chord (missed displaced second?)',
                                     observed=dict(x=round(found[1]), y=round(found[2]), pos=found[0]), score=round(found[3], 2), **w))
            else:
                items.append(qa.item('seconds', 'PASS', **w))
    return qa.report('seconds', RULES['seconds'], ctx.sc, items, scope=_scope(sel))


# ----------------------------------------------------------------------------- ties
def _lines_removed(ctx, pg, x0, x1, y0, y1, L, sp):
    lt = ctx.line_thickness(pg)
    A = (ctx.page(pg)['b'][max(0, y0):y1, max(0, x0):x1] > 0).astype(np.int32)
    if A.size == 0:
        return A.astype(bool)
    up = A.copy(); dn = A.copy()
    for r in range(1, A.shape[0]):
        up[r] = A[r] * (up[r - 1] + 1)
    for r in range(A.shape[0] - 2, -1, -1):
        dn[r] = A[r] * (dn[r + 1] + 1)
    run = up + dn - 1
    near = np.zeros(A.shape[0], bool)
    for ky in [L[0] - k * sp for k in (3, 2, 1)] + list(L) + [L[4] + k * sp for k in (1, 2, 3)]:
        r0 = int(round(ky - y0)); near[max(0, r0 - 2):max(0, r0 + 3)] = True
    M = (A > 0) & ~((run <= max(3, lt + 1, int(0.18 * sp))) & near[:, None])
    # rows crossing the whole window are staff/ledger lines whatever the line model says (the model can be a
    # few pixels off on a skewed scan; a 1-px remnant of a line then read as a flat 'arc' or hid the real tie)
    full = M.mean(axis=1) > 0.85
    for r in np.where(full)[0]:
        M[max(0, r - 1):r + 2] = False
    return M


def run_tiecheck(ctx, sel):
    """consecutive same-pitch notes of one (logical) voice: an arc between the heads <-> a tie in the data.
    Across a system or page break the arc is split in two: both halves are looked for (end of the first
    system, start of the next). An arc can also be a same-pitch SLUR: a flag is a question, not an answer."""
    items = []
    seq = defaultdict(list)
    for e in ctx.sc['events']:
        if not e.get('grace') and not e['rest']:
            seq[(e['part'], e['staff'], e.get('lv') or e['voice'])].append(e)
    # v3.0 (rc3): a tie may continue in ANOTHER voice of the same staff (piano voices split and merge at a
    # barline) and the last event of a voice can be tied too. rc2 paired only consecutive events of one voice,
    # so such ties were never measured (a coverage gap at the MIDI gate) or were flagged as having no target.
    from score import measure_starts
    starts, _ = measure_starts(ctx.sc)
    by_on = defaultdict(list)          # (part, staff, absolute onset) -> events
    for evs in seq.values():
        for e in evs:
            by_on[(e['part'], e['staff'], starts[e['measure']] + F(e['onset']))].append(e)

    def pitch(n):
        return (n['step'], n['alter'], n['octave'])

    def target(a, na, b):
        """the note na is tied to: the next event of its own voice, else (tie only) an event of another voice
        of the same staff starting exactly where na ends, with that pitch and a tie stop/continue."""
        if b is not None:
            nb = [n for n in b['notes'] if pitch(n) == pitch(na)]
            if nb:
                return b, nb[0]
        if na.get('tie') not in ('start', 'continue'):
            return None, None
        end = starts[a['measure']] + F(a['onset']) + F(a['dur'])
        for c in sorted(by_on.get((a['part'], a['staff'], end), []), key=lambda e: e['id']):
            if c is a or c is b:
                continue
            nc = [n for n in c['notes'] if pitch(n) == pitch(na) and n.get('tie') in ('stop', 'continue')]
            if nc:
                return c, nc[0]
        return None, None

    for k, evs in seq.items():
        evs.sort(key=lambda e: (e['measure'], F(e['onset'])))
        for a, b0 in zip(evs, evs[1:] + [None]):
            if not (in_sel(a, sel) or (b0 is not None and in_sel(b0, sel))):
                continue
            for na in a['notes']:
                tied = na.get('tie') in ('start', 'continue')
                if b0 is None and not tied:
                    continue
                b, nb = target(a, na, b0)
                if nb is None:
                    if tied:
                        items.append(qa.item('tiecheck', 'FLAGGED', kind='TIE-without-same-pitch-next', must_resolve=True,
                                             reason='tie start but neither the next event of this voice nor any event of the same staff starting '
                                                    'where the note ends has a note of that pitch',
                                             **where(ctx, a, na)))
                    continue
                w = where(ctx, a, na)
                w['to'] = nb['id']
                ba, bb = (na.get('src') or {}).get('bbox'), (nb.get('src') or {}).get('bbox')
                if not ba or not bb:
                    items.append(qa.item('tiecheck', 'SKIPPED', reason='a head of the pair has no box', **w))
                    continue
                sta, stb = ctx.staff_of(a), ctx.staff_of(b)
                pg = ctx.page_of(a)
                if sta is None or stb is None or ctx.page(pg) is None:
                    items.append(qa.item('tiecheck', 'UNAVAILABLE', reason='no staff layout/page image', **w))
                    continue
                split = ctx.page_of(b) != pg or sta.get('system') != stb.get('system')
                arcs = []
                if split:      # two half-arcs: after the first head to its system end, before the second head
                    xe = max(m[2] for m in sta['measures'])
                    arcs.append(_arc(ctx, pg, sta, ba[0] + ba[2], xe, ba[1] + ba[3] / 2))
                    # the second half starts after clef and key signature, a few spaces before the head (v2.2:
                    # from the system's left edge the clef/key took half the window)
                    Lb = ctx.local_lines(ctx.page_of(b), stb, bb[0])
                    xs = max(min(m[1] for m in stb['measures']), bb[0] - 3.0 * (Lb[4] - Lb[0]) / 4)
                    arcs.append(_arc(ctx, ctx.page_of(b), stb, xs, bb[0], bb[1] + bb[3] / 2))
                    arc = min([a for a in arcs if a is not None], default=None)   # rc4: a half-arc can be unmeasurable
                else:
                    # from head centre to head centre (heads masked): a tie's ends curve towards the heads, so
                    # it is never mistaken for a straight line remnant (v2.1 looked only between the heads)
                    arc = _arc(ctx, pg, sta, ba[0] + ba[2] / 2, bb[0] + bb[2] / 2, (ba[1] + ba[3] / 2 + bb[1] + bb[3] / 2) / 2)
                if arc is None:
                    items.append(qa.item('tiecheck', 'SKIPPED', reason='heads too close to measure an arc', **w))
                elif tied and arc < 0.55:
                    items.append(qa.item('tiecheck', 'FLAGGED', kind='TIE-in-data-no-arc', must_resolve=True,
                                         reason='tie in the data, no arc between the heads' + (' (system break)' if split else ''),
                                         score=round(arc, 2), **w))
                elif not tied and arc > 0.9:
                    items.append(qa.item('tiecheck', 'FLAGGED', kind='ARC-but-not-tied', must_resolve=True,
                                         reason='an arc joins two heads of the same pitch but the data has no tie '
                                                '(or it is a slur over a repeated note - look)', score=round(arc, 2), **w))
                else:
                    items.append(qa.item('tiecheck', 'PASS', score=round(arc, 2), **w))
    return qa.report('tiecheck', RULES['tiecheck'], ctx.sc, items, scope=_scope(sel))


def _arc(ctx, pg, st, xa, xb, y):
    L = ctx.local_lines(pg, st, (xa + xb) / 2)
    sp = (L[4] - L[0]) / 4
    if xb - xa < 12:
        return None
    x0 = int(xa + 0.15 * sp); x1 = int(xb - 0.15 * sp)
    if x1 - x0 < 4:
        return None
    # ties sit up to ~2 staff spaces from the head centre, long ties higher (v2.1: a fixed 1.9 cut them off)
    R = min(4.0, 2.4 + 0.08 * (xb - xa) / sp)
    M = _lines_removed(ctx, pg, x0, x1, int(y - R * sp), int(y + R * sp), L, sp)
    if M.size == 0:
        return None
    h = M.shape[0]; c = h // 2
    for e2 in ctx.sc['events']:
        for n2 in e2['notes']:
            b2 = (n2.get('src') or {}).get('bbox')
            if b2 and n2['src'].get('page') == pg:
                X0 = int(b2[0] - x0); Y0 = int(b2[1] - (y - R * sp))
                M[max(0, Y0):max(0, Y0 + int(b2[3])), max(0, X0):max(0, X0 + int(b2[2]))] = False
    # ledger lines exist only where the tied heads stand outside the staff (v2.2 try-and-error: virtual ledger
    # rows everywhere made short flat ties above the staff look like line remnants)
    hp = (L[4] - y) / (sp / 2)
    led = [L[0] - k * sp for k in (1, 2, 3) if hp >= 8 + 2 * k - 0.5] + [L[4] + k * sp for k in (1, 2, 3) if hp <= -2 * k + 0.5]
    LL = [ly_ - (y - R * sp) for ly_ in list(L) + led]

    def side(B, flip):
        if B.size == 0:
            return 0.0
        cols = B.any(0); cov = cols.mean()
        if cov == 0:
            return 0.0
        ys = [(np.where(B[:, j])[0][-1] if not flip else np.where(B[:, j])[0][0]) for j in range(B.shape[1]) if cols[j]]
        off = [min(abs(v - l) for l in LL) for v in ys]
        # a line remnant is flat to a pixel or two; a short tie is nearly flat too, so 0.2 sp (4 px here) called
        # short ties above the staff 'line remnants' (v2.2 try-and-error)
        lt_ = ctx.line_thickness(pg)
        straight_on_line = (max(ys) - min(ys)) <= max(2, lt_ // 2) and np.median(off) < max(2, lt_)
        return 0.0 if straight_on_line else float(cov)
    return max(side(M[:int(c - 0.25 * sp)], False), side(M[int(c + 0.25 * sp):], True))


# ----------------------------------------------------------------------------- alignment
def run_align(ctx, sel):
    """notes at one onset of one system line up vertically; x grows with onset. Distances are in LOCAL staff
    spaces (v2.1: a fixed 20 px). Evidence only: displaced seconds, grace notes and wide chords move heads."""
    items = []
    rows = defaultdict(list)
    for e in ctx.sc['events']:
        if e.get('grace') or e['rest']:
            continue
        st = ctx.staff_of(e)
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b and st is not None:
                rows[(ctx.page_of(e), st.get('system'), e['measure'], F(e['onset']))].append((b[0] + b[2] / 2, e, n, bool(n['src'].get('auto'))))
    bysys = defaultdict(list)
    for (pg, sy, m, o) in rows:
        bysys[(pg, sy, m)].append(o)
    for (pg, sy, m), ons in bysys.items():
        ons = sorted(set(ons))
        sp = ctx.page_spacing(pg) or 20.0
        med = {o: float(np.median([x for x, *_r in rows[(pg, sy, m, o)] if not _r[2]] or [x for x, *_ in rows[(pg, sy, m, o)]])) for o in ons}
        for o in ons:
            for x, e, n, auto in rows[(pg, sy, m, o)]:
                if not in_sel(e, sel):
                    continue
                w = where(ctx, e, n)
                prev = [med[q] for q in ons if q < o]; nxt = [med[q] for q in ons if q > o]
                bad = []
                if abs(x - med[o]) > 1.6 * sp:
                    bad.append(('off-column', round((x - med[o]) / sp, 1)))
                if prev and x < max(prev) - 0.3 * sp:
                    bad.append(('before-earlier-onset', round((x - max(prev)) / sp, 1)))
                if nxt and x > min(nxt) + 0.3 * sp:
                    bad.append(('after-later-onset', round((x - min(nxt)) / sp, 1)))
                # 3.0.0-rc4 (P1-01): a head that stands IN THE COLUMN of another onset of this bar and system (within
                # 0.5 sp of that onset's median x, where at least two other heads agree) and away from its own column
                # is strong evidence of a wrong onset / rhythm - must-resolve. Other alignment flags stay advisory
                # (wide chords, seconds, grace notes and cross-staff beams move heads legitimately).
                if bad:
                    other = [q for q in ons if q != o and abs(x - med[q]) < 0.5 * sp
                             and sum(1 for x2, e2, *_ in rows[(pg, sy, m, q)] if e2['id'] != e['id']) >= 2]
                    # the own column from OTHER events only: an event moved to an onset nobody else has is its
                    # own median (|x - med| = 0) and was never flagged (Birthday piano rhythm mutations)
                    own = [x2 for x2, e2, *_ in rows[(pg, sy, m, o)] if e2['id'] != e['id']]
                    if other and (not own or abs(x - float(np.median(own))) > 1.0 * sp):
                        items.append(qa.item('align', 'FLAGGED', kind='in-column-of-other-onset', must_resolve=True,
                                             reason=f'head stands in the column of onset {other[0]} but its onset is {o} '
                                                    '(rhythm / onset error?)', **w))
                        continue
                    items.append(qa.item('align', 'FLAGGED', kind=bad[0][0], must_resolve=False,
                                         reason=f'{bad[0][0]} by {bad[0][1]} staff spaces (onset {o}; wrong onset or swapped box?)', **w))
                else:
                    items.append(qa.item('align', 'PASS', **w))
    for e in events(ctx, sel):
        for n in e['notes']:
            if not (n.get('src') or {}).get('bbox'):
                items.append(qa.item('align', 'SKIPPED', reason='no box', **where(ctx, e, n)))
    return qa.report('align', RULES['align'], ctx.sc, items, scope=_scope(sel))


# ----------------------------------------------------------------------------- unclaimed heads
STRONG_HEAD = 0.9      # rc4: filled-ellipse score above which a blob in a chord column / at a rest is must-resolve


def run_extraheads(ctx, sel, thr=0.82):
    """notehead-shaped ink inside each staff zone that no note accounts for (missed notes; also beams, rests,
    text - high recall on purpose). One item per (staff, bar): PASS or FLAGGED with candidates."""
    import cv2
    items = []
    pts = defaultdict(list)
    for e in ctx.sc['events']:
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b:
                pts[n['src'].get('page')].append((b[0] + b[2] / 2, b[1] + b[3] / 2, n['id']))
    # 3.0.0-rc4 (P1-02): where a blob sits decides how strong the evidence is. Head columns (x of the heads of one
    # event of this staff-bar) and onset columns (median head x of every part at a (page, bar, onset)) let a blob be
    # classed as a head IN A CHORD COLUMN (a chord note the data lacks) or AT A REST (the data has a rest where the
    # print has a head). Only those, and only with a clear head shape, become must-resolve; the rest stays advisory
    # (beams, rests, text and dynamics give head-like blobs too - promoting every flag would block normal work).
    col_heads = defaultdict(list)          # (part, staff, measure) -> [(x, y)]
    onset_x = defaultdict(list)            # (page, measure, onset) -> [x]
    rests = defaultdict(list)              # (part, staff, measure) -> [onset]
    for e in ctx.sc['events']:
        if e.get('grace'):
            continue
        if e['rest'] or not e['notes']:
            rests[(e['part'], e['staff'], e['measure'])].append(e['onset'])
            continue
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b:
                col_heads[(e['part'], e['staff'], e['measure'])].append((b[0] + b[2] / 2, b[1] + b[3] / 2))
                onset_x[(n['src'].get('page'), e['measure'], e['onset'])].append(b[0] + b[2] / 2)
    for st in ctx.lay:
        if sel.get('parts') and st['part'] not in sel['parts']:
            continue
        pg = st['page']
        if ctx.page(pg) is None:
            continue
        f = ctx.line_model(pg, st)
        L = f((st['left'] + st['right']) / 2); sp = (L[4] - L[0]) / 4
        nl = ctx.nolines(pg, sp).astype(np.float32)
        M, a, bb = ell(sp)
        S = cv2.filter2D(nl, -1, M.astype(np.float32) / M.sum(), anchor=(a, bb))
        for m, x0, x1 in st['measures']:
            if sel.get('measures') and not sel['measures'][0] <= m <= sel['measures'][1]:
                continue
            cands = []
            for x in range(int(x0 + 1.2 * sp), int(x1 - 0.5 * sp), 2):
                Lx = f(x); spx = (Lx[4] - Lx[0]) / 4
                for pos in range(-5, 14):
                    y = int(round(Lx[4] - pos * spx / 2))
                    if not (2 <= x < S.shape[1] - 2 and 0 <= y < S.shape[0]):
                        continue
                    v = S[y, x]
                    if v < thr or S[y, x - 2] > v or S[y, x + 2] > v:
                        continue
                    if any(abs(px - x) < 1.0 * sp and abs(py - y) < 0.7 * sp for px, py, _ in pts.get(pg, [])):
                        continue
                    if any(abs(cx - x) < 15 and abs(cy - y) < 15 for cx, cy, _, _ in cands):
                        continue
                    near = min(pts.get(pg, []), key=lambda p: abs(p[0] - x) + abs(p[1] - y), default=None)
                    cands.append((x, y, pos, round(float(v), 2)))
            w = dict(part=st['part'], staff=st['staff'], measure=m, number=ctx.sc['measures'][m]['number'], page=pg,
                     system=st.get('system'), coordinate_space='page-px')
            if cands:
                key = (st['part'], st['staff'], m)
                heads = col_heads.get(key, [])
                rcols = [float(np.median(onset_x[(pg, m, o)])) for o in rests.get(key, []) if onset_x.get((pg, m, o))]
                obs = []
                for c in cands[:12]:
                    why = None
                    if c[3] >= STRONG_HEAD and -1 <= c[2] <= 9:
                        col = [hy for hx, hy in heads if abs(hx - c[0]) < 0.5 * sp]
                        if col and min(col) - 2.6 * sp <= c[1] <= max(col) + 2.6 * sp:
                            why = 'chord-column'
                        elif any(abs(rx - c[0]) < 0.6 * sp for rx in rcols):
                            why = 'at-rest'
                    obs.append(dict(x=c[0], y=c[1], pos=c[2], score=c[3], **({'strong': why} if why else {})))
                strong = [o for o in obs if o.get('strong')]
                kinds_ = sorted({o['strong'] for o in strong})
                items.append(qa.item('extraheads', 'FLAGGED',
                                     kind=('HEAD-' + '+'.join(k_.upper() for k_ in kinds_)) if strong else 'UNCLAIMED-HEADS',
                                     must_resolve=bool(strong),
                                     reason=(f'{len(strong)} clear notehead(s) in a chord column / where the data has a '
                                             'rest - a missing note? (look at the page; resolve with the reason)')
                                     if strong else f'{len(cands)} head-like blobs no note accounts for (missed note? '
                                     'rest/beam/text?)', observed=obs, **w))
            else:
                items.append(qa.item('extraheads', 'PASS', **w))
    return qa.report('extraheads', RULES['extraheads'], ctx.sc, items, scope=_scope(sel), params=dict(threshold=thr))


# ----------------------------------------------------------------------------- accidentals as glyphs
def _classify(g, sp):
    h, w = g.shape
    _classify.anchor = h / 2
    gap_ok = max(2, int(0.08 * sp))
    def vr(col):
        # the longest UNBROKEN vertical run of the column (3.0 rc3: counting all ink let a flat's bowl plus a
        # neighbour's stroke above it pass as a second full-height stroke - 27 of 556 MuseScore flats read as
        # naturals); a stroke of a sharp / natural / flat is one run, line removal keeps it whole
        r = np.where(col)[0]
        if not len(r):
            return (0, 0, 0)
        br = np.where(np.diff(r) > 1 + gap_ok)[0]          # a scan's pinhole gap (<= 0.08 sp) does not break a stroke
        starts = np.r_[0, br + 1]; ends = np.r_[br, len(r) - 1]
        k = int(np.argmax(ends - starts))
        return (int(ends[k] - starts[k] + 1), int(r[starts[k]]), int(r[ends[k]]))
    cols = [vr(g[:, j]) for j in range(w)]
    grp = []
    for j, (L_, t, b_) in enumerate(cols):
        if L_ >= 0.5 * h:
            if grp and j - grp[-1]['j1'] <= 1:
                grp[-1].update(j1=j, L=max(grp[-1]['L'], L_), t=min(grp[-1]['t'], t), b=max(grp[-1]['b'], b_))
            else:
                grp.append(dict(j0=j, j1=j, L=L_, t=t, b=b_))
    grp = [q for q in grp if q['j1'] - q['j0'] <= 0.3 * sp]
    if len(grp) >= 2:
        l, r = grp[0], grp[-1]
        # 3.0 rc3 (P1-01): sharp vs natural by three cues that hold across engravers, majority vote -
        #  * stroke offset: a natural's left stroke stands HIGHER at both ends (top and bottom), a sharp's strokes
        #    are level (or the right one slightly higher);
        #  * ink outside the two strokes: a sharp's slanted beams overhang both strokes, a natural's do not;
        #  * stroke length: a sharp's strokes run almost the whole height, a natural's about three quarters.
        # rc2 decided on the stroke tops alone; it read 521 of 523 MuseScore (Leland) naturals and 11 of the
        # Birthday Madrigals naturals as sharps (tests/musescore_accidental_gt.py, references/musescore-research.md)
        off = ((r['t'] - l['t']) + (r['b'] - l['b'])) / (2 * h)
        ink = g.sum()
        outside = (g[:, :l['j0']].sum() + g[:, r['j1'] + 1:].sum()) / max(1, ink)
        long_ = min(l['L'], r['L']) / h
        votes = int(off < 0.07) + int(outside >= 0.18) + int(long_ >= 0.83)
        # both strokes must reach the upper part: a flat's bowl side is a long column only in the lower part
        if l['L'] >= 0.5 * h and r['L'] >= 0.5 * h and r['t'] <= 0.33 * h and l['t'] <= 0.33 * h:
            return 'sharp' if votes >= 2 else 'natural'
    # flat: a full-height stem on the left, everything right of it in the lower part (the bowl). The bowl's
    # side can itself count as a long column, so the stem need not be the only one (v2.1 required exactly one
    # and missed most flats of a 400-dpi scan)
    if grp and grp[0]['L'] >= 0.8 * h and grp[0]['j0'] < 0.4 * w:
        right = g[:, grp[0]['j1'] + 2:]
        if right.size and right.sum() > 0:
            rows = np.where(right.any(1))[0]
            if rows.min() >= 0.35 * h and (len(grp) == 1 or all(q['t'] >= 0.35 * h for q in grp[1:])):
                _classify.anchor = (rows.min() + rows.max()) / 2       # bowl centre (font independent)
                return 'flat'
    return '?'


def _classify_rc2(g, sp):
    """rc2 rule, kept only so tests/musescore_accidental_gt.py can report old vs new on the same glyphs"""
    h, w = g.shape
    cols = []
    for j in range(w):
        r = np.where(g[:, j])[0]
        cols.append((len(r), int(r[0]), int(r[-1])) if len(r) else (0, 0, 0))
    grp = []
    for j, (L_, t, b_) in enumerate(cols):
        if L_ >= 0.5 * h:
            if grp and j - grp[-1]['j1'] <= 1:
                grp[-1].update(j1=j, L=max(grp[-1]['L'], L_), t=min(grp[-1]['t'], t), b=max(grp[-1]['b'], b_))
            else:
                grp.append(dict(j0=j, j1=j, L=L_, t=t, b=b_))
    grp = [q for q in grp if q['j1'] - q['j0'] <= 0.3 * sp]
    if len(grp) >= 2:
        l, r = grp[0], grp[-1]
        if l['L'] >= 0.75 * h and r['L'] >= 0.75 * h and abs(l['t'] - r['t']) < 0.25 * h:
            return 'sharp'
        if l['t'] < r['t'] - 0.12 * h and l['b'] < r['b'] - 0.12 * h:
            return 'natural'
    if grp and grp[0]['L'] >= 0.8 * h and grp[0]['j0'] < 0.4 * w:
        right = g[:, grp[0]['j1'] + 2:]
        if right.size and right.sum() > 0:
            rows = np.where(right.any(1))[0]
            if rows.min() >= 0.35 * h and (len(grp) == 1 or all(q['t'] >= 0.35 * h for q in grp[1:])):
                return 'flat'
    return '?'


def keysig_positions(clef, fifths):
    """staff positions of the key-signature accidentals (standard placement; treble8 = treble positions)"""
    if not fifths:
        return []
    tre_sharp = [8, 5, 9, 6, 3, 7, 4]          # F5 C5 G5 D5 A4 E5 B4 on the treble staff (0 = bottom line)
    tre_flat = [4, 7, 3, 6, 2, 5, 1]           # B4 E5 A4 D5 G4 C5 F4
    base = tre_sharp if fifths > 0 else tre_flat
    off = {'treble': 0, 'treble8': 0, 'treble8va': 0, 'bass': -2, 'bass8': -2, 'alto': -1, 'tenor': 1}.get(clef, 0)
    return [p + off for p in base[:abs(fifths)]]


def _grace_stem_part(cx, top, bot, grace_boxes, sp):
    """a component standing right above / below a grace head (its stem, flag, slash) - not an accidental: a grace
    note's own accidental is LEFT of its head (3.0 rc3: an acciaccatura's slashed flag read as a sharp)"""
    return any(gb[0] - 0.2 * sp <= cx <= gb[0] + gb[2] + 0.8 * sp and not top <= gb[1] + gb[3] / 2 <= bot
               for gb in grace_boxes)


TEMPLATE_MARGIN = 0.1


def _template_pick(scores, h_sp):
    """type read from this score's own glyph templates when the rule classifier gave '?': the best correlation
    must be >= 0.6, ahead of the runner-up by TEMPLATE_MARGIN, and the glyph tall enough. 3.0 rc3: a flat merged
    with a tuplet bracket scored natural 0.61 vs flat 0.59 and was read as a natural - a coin toss is no reading;
    left '?', the expected glyph is probed for instead"""
    if not scores:
        return None
    k = max(scores, key=scores.get)
    runner = max([v for kk, v in scores.items() if kk != k], default=-1.0)
    if scores[k] >= 0.6 and scores[k] - runner >= TEMPLATE_MARGIN and h_sp >= (1.9 if k == 'flat' else 2.3):
        return k
    return None


# how far left of a chord its accidentals can reach, in spaces. 3.0 rc3 (P1-01): MuseScore 4.7.8 (Leland) put the
# leftmost sign of 397 random 2-6 sign chords a median 2.6 sp and at most 5.77 sp left of the leftmost head;
# 14 of them were out of the rc2 window of 4.6 sp (tests/musescore_accidental_gt.py). Earlier notes still
# bound the window.
ACC_WINDOW_SP = 6.0


def run_accrules(ctx, sel):
    """accidental glyphs left of each chord, matched to notes by vertical anchor (sharp/natural: centre, flat:
    bowl). One item per note needing an accidental and per glyph found. Unmatched/ambiguous are kept."""
    import cv2
    items, proposal = [], []
    allb = defaultdict(list)
    graceb = defaultdict(list)
    for e in ctx.sc['events']:
        for n in e['notes']:
            if (n.get('src') or {}).get('bbox'):
                allb[n['src']['page']].append(n['src']['bbox'])
                if e.get('grace'):
                    graceb[n['src']['page']].append(n['src']['bbox'])
    groups = defaultdict(list)
    REC = []
    for e in events(ctx, sel):
        groups[(e['part'], e['staff'], e['measure'])].append(e)
    for (part, staff, m), evs in sorted(groups.items()):
        pg = ctx.sc['measures'][m]['page']
        st = ctx.staff_of(evs[0])
        if st is None or ctx.page(pg) is None:
            for e in evs:
                for n in e['notes']:
                    items.append(qa.item('accrules', 'UNAVAILABLE', reason='no staff layout/page image', **where(ctx, e, n)))
            continue
        evs = sorted(evs, key=lambda e: F(e['onset']))
        state = {}
        heads = [(n['src']['bbox'], e) for e in evs for n in e['notes'] if (n.get('src') or {}).get('bbox')]
        mx = ctx.measure_x(st, m)
        ml = mx[0] if mx else st['left']
        by_on = defaultdict(list)
        for e in evs:
            by_on[F(e['onset'])].append(e)
        # v3.0 (rc3): a grace note's accidental holds for the rest of the bar like any other (tenor m67: D#3
        # grace, then D3 with a printed natural - rc2 left graces out of the bar state, so the natural was 'not
        # needed', never looked for, and never recorded)
        gr_on = defaultdict(list)
        for e2 in ctx.sc['events']:
            if e2.get('grace') and e2['part'] == part and e2['staff'] == staff and e2['measure'] == m and not e2['rest']:
                gr_on[F(e2['onset'])].append(e2)
        for on in sorted(by_on):
            for e2 in sorted(gr_on.pop(on, []) + [x for o_, xs in list(gr_on.items()) if o_ < on for x in gr_on.pop(o_)],
                             key=lambda x: x['id']):
                for n2 in e2['notes']:
                    if n2.get('tie') not in ('stop', 'continue'):
                        state[ctx.written_pos(e2, n2)] = n2['alter']
            es = by_on[on]
            notes = [(n, e) for e in es for n in e['notes'] if (n.get('src') or {}).get('bbox')]
            for e in es:
                for n in e['notes']:
                    if not (n.get('src') or {}).get('bbox'):
                        items.append(qa.item('accrules', 'SKIPPED', reason='no box', **where(ctx, e, n)))
            if not notes:
                continue
            xl = min(n['src']['bbox'][0] for n, _ in notes)
            xc = float(np.median([n['src']['bbox'][0] + n['src']['bbox'][2] / 2 for n, _ in notes]))
            L = ctx.local_lines(pg, st, xc); sp = (L[4] - L[0]) / 4
            prev = [b[0] + b[2] for b, e2 in heads if F(e2['onset']) < on]
            xa = int(max([xl - ACC_WINDOW_SP * sp] + [p - 0.3 * sp for p in prev] + [ml + 0.3 * sp])); xb = int(xl - 0.05 * sp)
            info = []
            for n, e in notes:
                pos = ctx.written_pos(e, n)
                tiec = n.get('tie') in ('stop', 'continue')
                cur = state.get(pos)
                kacc = music.key_accidentals(__import__('score').attr_at(ctx.sc, e['part'], e['staff'], e['measure'], e['onset'], 'key'))
                need = (not tiec) and n['alter'] != (cur if cur is not None else kacc.get(n['step'], 0))
                if not tiec:
                    state[pos] = n['alter']
                info.append(dict(n=n, e=e, pos=pos, need=need, alter=n['alter'], printed=n.get('printed')))
            glyphs = []
            if xb - xa >= 0.4 * sp:
                ys = [L[4] - i['pos'] * sp / 2 for i in info]
                # the window always covers the whole staff: a glyph cut by the window edge got a wrong anchor
                # (v2.2 try-and-error: key-signature sharps read 1.3 steps low next to low notes)
                ya = int(max(0, min(min(ys) - 2.2 * sp, L[0] - 1.6 * sp))); yb = int(max(max(ys) + 2.2 * sp, L[4] + 1.6 * sp))
                A = (ctx.page(pg)['b'][ya:yb, max(0, xa):xb] > 0).astype(np.int32)
                if A.size:
                    up = A.copy(); dn = A.copy()
                    for r in range(1, A.shape[0]):
                        up[r] = A[r] * (up[r - 1] + 1)
                    for r in range(A.shape[0] - 2, -1, -1):
                        dn[r] = A[r] * (dn[r + 1] + 1)
                    run = up + dn - 1
                    near = np.zeros(A.shape[0], bool)
                    for ky in [L[0] - k * sp for k in (5, 4, 3, 2, 1)] + list(L) + [L[4] + k * sp for k in (1, 2, 3, 4, 5)]:
                        # +-0.15 sp, at least 3 px: the local line estimate can be a few px off on a scan, and a
                        # line left in a glyph made naturals read as sharps (3.0 rc3, P1-01)
                        tl = max(3, int(round(0.15 * sp)))
                        r0 = int(round(ky - ya)); near[max(0, r0 - tl):max(0, r0 + tl + 1)] = True
                    nlm = ((A > 0) & ~((run <= max(4, ctx.line_thickness(pg) + 1, int(0.22 * sp))) & near[:, None])).astype(np.uint8)
                    for bb in allb.get(pg, []):
                        x0, y0 = int(bb[0] - xa) + 1, int(bb[1] - ya)
                        nlm[max(0, y0):max(0, y0 + int(bb[3])), max(0, x0):max(0, x0 + int(bb[2]) - 1)] = 0
                        # cut the stem off at the head's side: a stem-down note's stem runs right beside its
                        # accidental and the two merged into one over-tall component (v2.2 try-and-error: all
                        # nine 'accidental needed, no glyph' flags were stem-down notes with a visible flat/sharp)
                        for cx in list(range(x0 - 3, x0 + 4)) + list(range(x0 + int(bb[2]) - 5, x0 + int(bb[2]) + 2)):
                            if not (0 <= cx < nlm.shape[1]):
                                continue
                            col = A[:, cx]
                            yc0 = min(max(0, int(y0 + bb[3] / 2)), A.shape[0] - 1)
                            for dirn in (1, -1):
                                yy_ = yc0
                                while 0 <= yy_ < A.shape[0] and col[yy_]:
                                    yy_ += dirn
                                if abs(yy_ - yc0) >= 2.5 * sp:
                                    lo_, hi_ = sorted((yc0, yy_))
                                    lw = ctx.line_thickness(pg) + 1
                                    nlm[lo_:hi_ + 1, max(0, cx - lw // 2):cx + lw // 2 + 1] = 0
                    nc, lab, stt, _ = cv2.connectedComponentsWithStats(cv2.dilate(nlm, np.ones((3, 3), np.uint8), iterations=2))
                    for c in range(1, nc):
                        x, y, w_, h, _a = stt[c]
                        if not (1.4 * sp <= h <= 4.2 * sp and 0.35 * sp <= w_ <= 1.9 * sp):
                            continue
                        gm = (lab[y:y + h, x:x + w_] == c) & (nlm[y:y + h, x:x + w_] > 0)
                        if not gm.any() or gm.sum() < 0.18 * w_ * h:
                            continue
                        # flags of an earlier note (just right of its head, above it for stems up / below for
                        # stems down) are accidental-sized too (v2.2: 16th flags read as sharps/naturals)
                        gx0, gx1 = max(0, xa) + x, max(0, xa) + x + w_
                        if any(b[0] + b[2] - 0.3 * sp <= gx0 <= b[0] + b[2] + 1.2 * sp and
                               (ya + y + h < b[1] + b[3] or ya + y > b[1]) for b, e2 in heads if F(e2['onset']) < on):
                            continue
                        # a grace note's stem, flag and slash stand right above/below its small head and are
                        # accidental-sized; its own accidental is LEFT of the head (3.0 rc3: an acciaccatura's
                        # slashed flag read as a sharp once line removal got wider)
                        if _grace_stem_part((gx0 + gx1) / 2, ya + y, ya + y + h, graceb.get(pg, []), sp):
                            continue
                        typ = _classify(gm, sp)
                        yc = ya + y + _classify.anchor          # sharp/natural: centre; flat: bowl centre
                        glyphs.append(dict(type=typ, rule=typ, pos=round((L[4] - yc) / (sp / 2), 2), x=int(max(0, xa) + x),
                                           y=int(yc), h=round(h / sp, 2), w=round(w_ / sp, 2), top=ya + y, bot=ya + y + h, L4=L[4], sp=sp,
                                           mask=cv2.resize(gm.astype(np.float32), (16, 40), interpolation=cv2.INTER_AREA)))
            # key signature at the start of a system is not an accidental (v2.2: 2.1 flagged every system's key)
            first_in_system = mx is not None and abs(mx[0] - min(mm[1] for mm in st['measures'])) < 1 and on == min(by_on)
            if first_in_system:
                # everything left of the first head's accidental zone is clef / key signature / time signature
                # (v2.2: matching key-signature positions alone missed clef fragments and cut glyphs)
                for gph in glyphs:
                    if gph['x'] < xl - 1.6 * sp:
                        gph['keysig'] = True
            glyphs = [gph for gph in glyphs if not gph.get('keysig')]
            REC.append((part, staff, m, on, pg, info, dict(L=list(L), sp=sp, xl=xl, st=st), glyphs))
    # glyph templates learned on this score (the rule classifier is font dependent; 2.1 did this too)
    tpl = defaultdict(list)
    for *_, glyphs in REC:
        for gph in glyphs:
            if gph['type'] in ('sharp', 'flat', 'natural'):
                tpl[gph['type']].append(gph['mask'])
    TPL = {k: np.mean(v, 0) for k, v in tpl.items() if len(v) >= 3}
    SIZE = defaultdict(list)
    for *_, glyphs in REC:
        for gph in glyphs:
            if gph['type'] in TPL and gph.get('w'):
                SIZE[gph['type']].append((gph['w'], gph['h']))
    SIZE = {k: (float(np.median([a for a, _ in v])), float(np.median([b for _, b in v]))) for k, v in SIZE.items()}

    def corr(a_, b_):
        a_ = a_ - a_.mean(); b_ = b_ - b_.mean()
        return float((a_ * b_).sum() / np.sqrt((a_ * a_).sum() * (b_ * b_).sum() + 1e-9))
    for *_, glyphs in REC:
        for gph in glyphs:
            sc_ = {k: corr(gph['mask'], t) for k, t in TPL.items()}
            gph['tpl'] = {k: round(v, 2) for k, v in sc_.items()}
            # rule type must be confirmed by this score's own templates (v2.2: 16th-note flags passed the rule
            # classifier as sharps with template correlation 0.30-0.37; real accidentals here score >= 0.8)
            if gph['type'] in ('sharp', 'flat', 'natural') and sc_.get(gph['type'], 1) < 0.42:
                gph['type'] = '?'
            if gph['type'] == '?' and sc_:
                k_ = _template_pick(sc_, gph['h'])
                if k_:
                    gph['type'] = k_
                    yc = (gph['top'] + gph['bot']) / 2 if k_ != 'flat' else gph['bot'] - 0.75 * gph['sp']
                    gph['pos'] = round((gph['L4'] - yc) / (gph['sp'] / 2), 2)
                    gph['y'] = int(yc)
    def probe(pg, geo, pos, typ):
        """second look for an expected accidental: slide this score's own template for that glyph over the
        place left of the head (v2.2 try-and-error: glyphs touching a slur or a stem merged into components
        the size filter dropped)"""
        if typ not in TPL or typ not in SIZE:
            return 0.0, None
        sp_, L_ = geo['sp'], geo['L']
        gw, gh = int(round(SIZE[typ][0] * sp_)), int(round(SIZE[typ][1] * sp_))
        nl_ = ctx.nolines(pg, sp_)
        y_anchor = L_[4] - pos * sp_ / 2
        best = (0.0, None)
        for dy in range(-int(0.3 * sp_), int(0.3 * sp_) + 1, 2):
            top = int(y_anchor + dy - (gh - 0.75 * sp_ if typ == 'flat' else gh / 2))
            for xr in range(int(geo['xl'] - 0.05 * sp_), int(geo['xl'] - 2.6 * sp_), -2):
                x0_ = xr - gw
                if top < 0 or x0_ < 0:
                    continue
                win = nl_[top:top + gh, x0_:xr]
                if win.shape != (gh, gw) or win.sum() < 0.12 * gw * gh:
                    continue
                v = corr(cv2.resize(win.astype(np.float32), (16, 40), interpolation=cv2.INTER_AREA), TPL[typ])
                if v > best[0]:
                    best = (round(v, 2), [x0_, top, gw, gh])
        return best

    for (part, staff, m, on, pg, info, geo, glyphs) in REC:
            for gph in glyphs:
                gph.pop('mask', None)
            used = set()
            # only glyphs that read as an accidental take part (rests, flags, slurs and text are also
            # accidental-sized; v2.1 dropped unclassified glyphs here too)
            glyphs = [gph for gph in glyphs if gph['type'] in ('sharp', 'flat', 'natural')]
            for gph in glyphs:
                cand = sorted([i for i in info if abs(i['pos'] - gph['pos']) <= 0.6], key=lambda i: abs(i['pos'] - gph['pos']))
                w = dict(part=part, staff=staff, measure=m, number=ctx.sc['measures'][m]['number'], page=pg,
                         observed=gph, coordinate_space='page-px')
                if not cand:
                    # grace notes have no boxes; their accidentals are checked against the grace pitch
                    # (v2.2 try-and-error: this found a grace F#3 that is printed D#3)
                    gr = [(e2, n2) for e2 in ctx.sc['events'] if e2.get('grace') and e2['part'] == part
                          and e2['staff'] == staff and e2['measure'] == m for n2 in e2['notes']]
                    gr = [(e2, n2) for e2, n2 in gr if abs(ctx.written_pos(e2, n2) - gph['pos']) <= 0.6]
                    if gr:
                        e2, n2 = gr[0]
                        exp = {1: 'sharp', -1: 'flat', 0: 'natural', 2: 'double-sharp', -2: 'double-flat'}[n2['alter']]
                        ok = gph['type'] == exp
                        items.append(qa.item('accrules', 'PASS' if ok else 'FLAGGED', kind='grace-accidental' if ok else
                                             'GRACE-acc-mismatch', must_resolve=not ok,
                                             reason=f'{gph["type"]} glyph at grace note {music.pitch_str(n2["step"], n2["alter"], n2["octave"])}',
                                             **dict(w, event=e2['id'], note=n2['id'])))
                        continue
                    items.append(qa.item('accrules', 'FLAGGED', kind='GLYPH-no-note', must_resolve=gph['type'] != '?',
                                         reason=f'{gph["type"]} glyph at pos {gph["pos"]} - no note there (missed note? wrong pitch? other voice?)', **w))
                    continue
                i = cand[0]
                if len(cand) > 1 and abs(cand[0]['pos'] - cand[1]['pos']) < 0.3:
                    w['ambiguous'] = [c['n']['id'] for c in cand[:2]]
                used.add(id(i['n']))
                exp = {1: 'sharp', -1: 'flat', 0: 'natural', 2: 'double-sharp', -2: 'double-flat'}[i['alter']]
                if gph['type'] in ('sharp', 'flat', 'natural') and gph['type'] != exp:
                    items.append(qa.item('accrules', 'FLAGGED', kind='GLYPH-type', must_resolve=True,
                                         reason=f'glyph reads {gph["type"]}, the note is {exp}', **dict(w, **where(ctx, i['e'], i['n']))))
                else:
                    items.append(qa.item('accrules', 'PASS', kind='glyph-matched', **dict(w, **where(ctx, i['e'], i['n']))))
                    if gph['type'] == exp:
                        _printed_gap(ctx, items, proposal, i)
            for i in info:
                if i['need'] and id(i['n']) not in used:
                    exp = {1: 'sharp', -1: 'flat', 0: 'natural', 2: 'double-sharp', -2: 'double-flat'}[i['alter']]
                    v, box = probe(pg, geo, i['pos'], exp)
                    if v >= 0.6:
                        items.append(qa.item('accrules', 'PASS', kind='glyph-by-template', observed=dict(corr=v, box=box),
                                             reason=f'{exp} found by template (corr {v})', **where(ctx, i['e'], i['n'])))
                        _printed_gap(ctx, items, proposal, i)
                        continue
                    items.append(qa.item('accrules', 'FLAGGED', kind='NEED-no-glyph', must_resolve=True,
                                         reason=f'alter {i["alter"]:+d} needs an accidental, no glyph at its height'
                                                f' (best template match {v})', **where(ctx, i['e'], i['n'])))
                elif not i['need'] and id(i['n']) not in used:
                    items.append(qa.item('accrules', 'PASS', kind='no-accidental-needed', **where(ctx, i['e'], i['n'])))
    rep = qa.report('accrules', RULES['accrules'], ctx.sc, items, scope=_scope(sel))
    rep['proposal'] = dict(base_revision=ctx.revision, patch=proposal)
    return rep


def _printed_gap(ctx, items, proposal, i):
    """v3.0 (rc3): the page shows the accidental (glyph of the note's own alteration) but the data does not
    record it as printed. rc2 compared glyphs with pitches only, so 23 printed accidentals of the real run were
    never recorded and the MusicXML showed e.g. C#3 without its sharp until MuseScore re-derived it. Proposed
    as a patch (check.py run --checks accrules --apply), must be resolved before release."""
    if i['printed'] == i['alter']:
        return
    proposal.append(dict(note=i['n']['id'], old=i['printed'], printed=i['alter']))
    items.append(qa.item('accrules', 'FLAGGED', kind='PRINTED-not-recorded', must_resolve=True,
                         reason=f'the page prints the accidental of this note ({i["alter"]:+d}); the data records '
                                f'printed={i["printed"]} - apply the proposal', **where(ctx, i['e'], i['n'])))


def apply_printed(ctx, rep):
    """apply the accrules printed-accidental proposal through the score data (base revision must match)"""
    prop = rep.get('proposal') or {}
    if not prop.get('patch'):
        return 0
    if prop['base_revision'] != ctx.revision:
        raise ValueError(f'proposal made for revision {prop["base_revision"]}, score is {ctx.revision}: re-run accrules')
    notes = {n['id']: n for e in ctx.sc['events'] for n in e['notes']}
    for p in prop['patch']:
        notes[p['note']]['printed'] = p['printed']
    ctx.save_score()
    return len(prop['patch'])


# ----------------------------------------------------------------------------- boxes (proposal, not a write)
def rebox_sig(e, n):
    return f"{e['onset']}|{e['voice']}|{e['staff']}|{n['step']}{n['alter']}{n['octave']}"


def run_boxes(ctx, sel):
    """proposal: (1) hand-measured boxes from overrides, (2) re-pair OMR boxes of one staff position within a bar
    in onset order (after onset corrections), (3) ESTIMATE boxes for notes without one (onset alignment + pitch
    position, refined on the image). An estimated box is not evidence that the head exists: it is marked
    auto=True and verify reports it as such. One candidate head is never given to two notes."""
    from score import attr_at
    sc, W = ctx.sc, ctx.W
    # v3.0: overrides.rebox (documented since 2.2, never read): note ids, or event ids / id prefixes, whose box
    # is known to be wrong (typically an event moved to another onset after a correction keeps the box of the
    # head it was read from). They are treated as box-less for this proposal, so they are estimated again and
    # never serve as a column or a claimed head for their neighbours.
    # v3.0 (rc3): an estimated box, once made, is KEPT on later runs. Re-estimating every auto box on every run made
    # the proposal non-idempotent: boxes drifted by a pixel (or jumped to another head when a neighbouring staff
    # changed), which voided the pitch reviews bound to them. Only notes without a box and notes listed in
    # overrides.rebox are estimated (again).
    rb = [str(r) for r in W.get('rebox', [])]
    marked, redo = [], set()
    for e in sc['events']:
        for n in e['notes']:
            s_ = n.get('src') or {}
            # a rebox entry is done once: the new box is bound to the event it was estimated for (onset, voice,
            # pitch); it is estimated again only when that changes
            if rb and s_.get('bbox') and any(n['id'] == r or n['id'].startswith(r + '.') for r in rb) \
                    and s_.get('rebox_sig') != rebox_sig(e, n):
                redo.add(n['id'])
                if not s_.get('auto'):
                    s_['auto'] = True
                    marked.append(s_)
    try:
        return _run_boxes(ctx, sel, sc, W, redo)
    finally:
        for s_ in marked:
            s_.pop('auto', None)


def _run_boxes(ctx, sel, sc, W, redo=frozenset()):
    from score import attr_at
    patch, items = [], []
    for e in sc['events']:
        for n in e['notes']:
            if n['id'] in W.get('bbox_fix', {}):
                patch.append(dict(note=n['id'], old=(n.get('src') or {}).get('bbox'), new=W['bbox_fix'][n['id']],
                                  method='hand', page=ctx.page_of(e), reason='overrides.bbox_fix'))
    grp = defaultdict(list)
    for e in sc['events']:
        if not in_sel(e, sel):
            continue
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if not b or n['src'].get('auto') or n['id'] in W.get('bbox_fix', {}):
                continue
            grp[(e['part'], e['staff'], e['measure'], ctx.written_pos(e, n))].append((F(e['onset']), n))
    for k, v in grp.items():
        if len(v) < 2 or len({o for o, _ in v}) < 2:
            continue
        v.sort(key=lambda t: t[0])
        bx = sorted([t[1]['src']['bbox'] for t in v], key=lambda b: b[0])
        for (o, n), b in zip(v, bx):
            if n['src']['bbox'] != b:
                patch.append(dict(note=n['id'], old=n['src']['bbox'], new=b, method='reordered',
                                  reason='same staff position in one bar: boxes follow onset order'))
    known = defaultdict(list)
    for e in sc['events']:
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b and not n['src'].get('auto'):
                known[(e['part'], e['staff'], e['measure'])].append((F(e['onset']), b[0] + b[2] / 2))
    samp = defaultdict(list)
    for e in sc['events']:
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b and not n['src'].get('auto'):
                samp[e['measure']].append((F(e['onset']), b[0] + b[2] / 2))
    def estimate(e, n, samp, claimed):
        """-> (x, y, found, support, reason) or None (no layout). x: the onset column of the other staves when
        it lies between this staff's own neighbours, else onset-proportional between those neighbours; then a
        local search for head-like ink (ring score for open heads) that skips heads already boxed in this bar."""
        st = ctx.staff_of(e)
        m = e['measure']; pg = ctx.page_of(e)
        mx = ctx.measure_x(st, m) if st is not None else None
        if st is None or mx is None or ctx.page(pg) is None:
            return None
        ml, mr = mx
        on = F(e['onset']); Lm = F(sc['measures'][m]['length'])
        L = ctx.local_lines(pg, st, (ml + mr) / 2); sp = (L[4] - L[0]) / 4
        kn = sorted(known.get((e['part'], e['staff'], m), []))
        left = [(ok, xk) for ok, xk in kn if ok < on]; right = [(ok, xk) for ok, xk in kn if ok > on]
        lo_o, lo_x = left[-1] if left else (F(0), ml + 1.0 * sp)
        hi_o, hi_x = right[0] if right else (Lm, mr - 0.6 * sp)
        lob = (lo_x + 0.6 * sp) if left else ml + 0.3 * sp
        hib = (hi_x - 0.6 * sp) if right else mr - 0.3 * sp
        col = [x for o, x, p in samp.get(m, []) if o == on and p != (e['part'], e['staff'])]
        x_own = lo_x + (hi_x - lo_x) * float((on - lo_o) / (hi_o - lo_o)) if hi_o > lo_o else (lo_x + hi_x) / 2
        tries = []
        if col and lob - 0.5 * sp <= float(np.median(col)) <= hib + 0.5 * sp:
            tries.append((float(np.median(col)), 1.4))
        # fallback (v2.2 try-and-error: a column taken from one mis-linked box in another staff hid the head)
        tries.append((x_own, max(2.0, (hib - lob) / sp / 2 + 0.5)))
        for x, R in tries:
            r = _search(e, n, st, pg, m, sp, lob, hib, x, R, claimed)
            if r[2]:
                return r
        return r

    def _search(e, n, st, pg, m, sp, lob, hib, x, R, claimed):
        x = min(max(x, lob), hib) if lob <= hib else (lob + hib) / 2
        pos = ctx.written_pos(e, n)
        nl = ctx.nolines(pg, sp)
        hollow = HL.hollow_expected(e)
        other = [((n2['src']['bbox'][0] + n2['src']['bbox'][2] / 2), n2['src']['bbox'][1] + n2['src']['bbox'][3] / 2)
                 for e2 in sc['events'] if e2['part'] == e['part'] and e2['staff'] == e['staff'] and e2['measure'] == m
                 and e2 is not e for n2 in e2['notes'] if (n2.get('src') or {}).get('bbox') and not n2['src'].get('auto')]
        B = ctx.page(pg)['b']; lt = ctx.line_thickness(pg)
        best = None
        for dx in range(-int(R * sp), int(R * sp) + 1, 2):
            xx = x + dx
            # a claim only blocks the same staff (v2.2 try-and-error: staff positions are staff-relative, so a
            # claim made in the staff above blocked the real head in the staff below)
            if xx < lob or xx > hib or any(c[0] == pg and c[4] == (e['part'], e['staff']) and abs(c[1] - xx) < 0.8 * sp
                                          and c[3] == pos and c[2] != n['id'] for c in claimed):
                continue
            Lx = ctx.local_lines(pg, st, xx); yy = Lx[4] - pos * (Lx[4] - Lx[0]) / 8
            if any(abs(ox - xx) < 0.9 * sp and abs(oy - yy) < 0.9 * sp for ox, oy in other):
                continue
            s_ = (ring(B, xx, yy, sp, Lx, lt) + 0.3) if hollow else head_score(nl, xx, yy, sp)
            val = s_ - 0.12 * abs(dx) / sp
            if best is None or val > best[0]:
                best = (val, xx, s_, yy)
        found = bool(best and best[2] > (0.55 if hollow else 0.6))
        if found:
            x, y = best[1], best[3]
        else:
            Lx = ctx.local_lines(pg, st, x); y = Lx[4] - pos * (Lx[4] - Lx[0]) / 8
        return x, y, found, (round(best[2], 2) if best else 0.0), sp, pg, pos

    todo = [(e, n) for e in sorted(events(ctx, sel), key=lambda e: (e['part'], e['staff'], e['measure'], F(e['onset'])))
            for n in e['notes'] if (not (n.get('src') or {}).get('bbox') or n['id'] in redo)
            and n['id'] not in W.get('bbox_fix', {})]
    # samples tagged with their staff so a note never votes for its own column
    samp2 = defaultdict(list)
    for e in sc['events']:
        for n in e['notes']:
            b = (n.get('src') or {}).get('bbox')
            if b and not n['src'].get('auto'):
                samp2[e['measure']].append((F(e['onset']), b[0] + b[2] / 2, (e['part'], e['staff'])))
    res, claimed = {}, []
    for e, n in todo:                                   # pass 1: columns from boxes the engine found
        r = estimate(e, n, samp2, claimed)
        res[n['id']] = r
        if r:
            claimed.append((r[5], r[0], n['id'], r[6], (e['part'], e['staff'])))
    # pass 2: notes estimated in several staves at one onset (a bar the engine missed everywhere) share a
    # column - the median of the confident pass-1 positions
    conf = defaultdict(list)
    for e, n in todo:
        r = res[n['id']]
        if r and r[2]:
            conf[e['measure']].append((F(e['onset']), r[0], (e['part'], e['staff'])))
    for e, n in todo:
        r = res[n['id']]
        if not r:
            continue
        col = [x for o, x, p in conf.get(e['measure'], []) if o == F(e['onset']) and p != (e['part'], e['staff'])]
        if len(col) >= 2 and (not r[2] or abs(float(np.median(col)) - r[0]) > 0.7 * r[4]):
            s3 = defaultdict(list); s3[e['measure']] = [(F(e['onset']), float(np.median(col)), ('*', 0))]
            claimed2 = [c for c in claimed if c[2] != n['id']]
            r2 = estimate(e, n, s3, claimed2)
            if r2 and r2[2]:
                res[n['id']] = r2
                claimed = claimed2 + [(r2[5], r2[0], n['id'], r2[6], (e['part'], e['staff']))]
    # grace notes: small heads between the previous head and the main note, last grace nearest the main note
    # (v2.2 try-and-error: graces had no boxes, so they got no names on the page and no accidental check)
    for e in sorted((e for e in sc['events'] if e.get('grace') and in_sel(e, sel) and not e['rest']),
                    key=lambda e: (e['part'], e['measure'], F(e['onset']), e['id']), reverse=True):
        if all((n.get('src') or {}).get('bbox') and n['id'] not in redo for n in e['notes']):
            continue
        main = [e2 for e2 in sc['events'] if not e2.get('grace') and e2['part'] == e['part'] and e2['staff'] == e['staff']
                and e2['measure'] == e['measure'] and e2['onset'] == e['onset'] and not e2['rest']]
        mb = [n2['src']['bbox'] for e2 in main for n2 in e2['notes'] if (n2.get('src') or {}).get('bbox')]
        st = ctx.staff_of(e); pg = ctx.page_of(e)
        if not mb or st is None or ctx.page(pg) is None:
            for n in e['notes']:
                items.append(qa.item('boxes', 'UNAVAILABLE', kind='grace', reason='no main note box / layout', **where(ctx, e, n)))
            continue
        xr = min(b[0] for b in mb) - 0.1 * (ctx.local_lines(pg, st, mb[0][0])[4] - ctx.local_lines(pg, st, mb[0][0])[0]) / 4
        sp = (ctx.local_lines(pg, st, xr)[4] - ctx.local_lines(pg, st, xr)[0]) / 4
        prev = [b[0] + b[2] for e2 in sc['events'] if e2['part'] == e['part'] and e2['staff'] == e['staff']
                and e2['measure'] == e['measure'] and not e2.get('grace') and F(e2['onset']) < F(e['onset'])
                for n2 in e2['notes'] for b in [(n2.get('src') or {}).get('bbox')] if b]
        xl_ = max(prev + [xr - 4.5 * sp]) + 0.2 * sp
        # graces of this onset after this one (in id order) sit further right: they were placed first
        taken = [p_['new'][0] for p_ in patch if p_.get('grace_of') == (e['part'], e['staff'], e['measure'], e['onset'])]
        if taken:
            xr = min(taken) - 0.05 * sp
        nl = ctx.nolines(pg, sp)
        for n in e['notes']:
            pos = ctx.written_pos(e, n)
            best = None
            for xx in range(int(xr - 0.45 * sp), int(xl_), -1):
                Lx = ctx.local_lines(pg, st, xx); yy = Lx[4] - pos * (Lx[4] - Lx[0]) / 8
                v = head_score(nl, xx, yy, 0.7 * sp)
                if best is None or v > best[0] + 0.02:
                    best = (v, xx, yy)
            found = bool(best and best[0] > 0.6)
            x, y = (best[1], best[2]) if best else (xr - 0.6 * sp, ctx.local_lines(pg, st, xr)[4] - pos * sp / 2)
            wb, hb = int(0.9 * sp), int(0.7 * sp)
            patch.append(dict(note=n['id'], old=(n.get('src') or {}).get('bbox'), new=[round(x - wb / 2, 1), round(y - hb / 2, 1), wb, hb],
                              method='estimated', page=pg, image_support=round(best[0], 2) if best else 0.0,
                              grace_of=(e['part'], e['staff'], e['measure'], e['onset']),
                              reason='grace head found left of the main note' if found else
                                     'NO grace head found: position estimated - look at the page'))
            items.append(qa.item('boxes', 'PASS' if found else 'FLAGGED', kind='estimated-grace-box', must_resolve=not found,
                                 reason=patch[-1]['reason'], **where(ctx, e, n)))
    for e, n in todo:
        w = where(ctx, e, n)
        r = res[n['id']]
        if r is None:
            items.append(qa.item('boxes', 'UNAVAILABLE', reason='no staff layout / measure not in layout / no image', **w))
            continue
        x, y, found, support, sp, pg, pos = r
        wbox, hbox = int(1.3 * sp), int(sp)
        patch.append(dict(note=n['id'], old=(n.get('src') or {}).get('bbox'),
                          rebox_sig=rebox_sig(e, n) if n['id'] in redo else None,
                          new=[round(x - wbox / 2, 1), round(y - hbox / 2, 1), wbox, hbox], method='estimated',
                          page=pg, image_support=support,
                          reason='head found near the estimated place' if found else
                                 'NO head-like ink found: position from onset/pitch only - look at the page'))
        items.append(qa.item('boxes', 'FLAGGED' if not found else 'PASS', kind='estimated-box',
                             must_resolve=not found, reason=patch[-1]['reason'], **w))
    rep = qa.report('boxes', RULES['boxes'], sc, items, scope=_scope(sel))
    rep['proposal'] = dict(base_revision=ctx.revision, patch=patch)
    return rep


def apply_boxes(ctx, rep):
    """apply a boxes proposal through the score API (base revision must match; atomic save)"""
    prop = rep['proposal']
    if prop['base_revision'] != ctx.revision:
        raise ValueError(f'proposal made for revision {prop["base_revision"]}, score is {ctx.revision}: re-run boxes')
    notes = {n['id']: (e, n) for e in ctx.sc['events'] for n in e['notes']}
    for p in prop['patch']:
        if p['note'] not in notes:
            raise ValueError(f'note {p["note"]} vanished')
    for p in prop['patch']:
        e, n = notes[p['note']]
        src = n.setdefault('src', {})
        src.setdefault('bbox_history', []).append(dict(old=src.get('bbox'), method=p['method'], at=qa.now()))
        src['bbox'] = p['new']
        src['page'] = p.get('page') or src.get('page') or ctx.page_of(e)
        if p.get('rebox_sig'):
            src['rebox_sig'] = p['rebox_sig']
        if p['method'] == 'estimated':
            src['auto'] = True
            src['image_support'] = p.get('image_support')
        else:
            src.pop('auto', None)
    ctx.save_score()
    return len(prop['patch'])


# ----------------------------------------------------------------------------- lyric syllables on their notes
def run_lyricpos(ctx, sel):
    """3.0 rc3 (P1-03): each syllable of the reviewed lyric lines (lyrics_final.json) against the note it is bound
    to. The syllables' page positions are fixed by the page; the order-preserving assignment of lyrics.align
    (LYR-1 anchors) is re-run against the CURRENT note positions, and a syllable bound to another note than the
    assignment gives is flagged. Catches a syllable moved to a neighbouring note (a melisma shifted by one), which
    no notehead check sees. Advisory: not a release requirement in 3.0 (references/review.md)."""
    import json as _json, copy as _copy
    import lyrics as LY
    items = []
    p = os.path.join(ctx.work, 'lyrics_final.json')
    if not os.path.exists(p):
        return qa.report('lyricpos', RULES['lyricpos'], ctx.sc, [], scope=_scope(sel), params={})
    lyr = _json.load(open(p, encoding='utf-8'))
    ev = {e['id']: e for e in ctx.sc['events']}
    for sid, rec in lyr.items():
        if not isinstance(rec, dict) or not rec.get('syllables') or not rec.get('notes'):
            continue
        notes = []
        for nt in rec['notes']:
            e = ev.get(nt['id'])
            if e is None or e['rest'] or not e['notes']:
                continue
            bbs = [(n.get('src') or {}).get('bbox') for n in e['notes']]
            bbs = [b for b in bbs if b]
            x = float(np.mean([b[0] + b[2] / 2 for b in bbs])) if bbs else nt['x']
            xl = min(b[0] for b in bbs) if bbs else None
            d = dict(id=e['id'], x=x)
            if xl is not None:
                d['xl'] = xl
            notes.append(d)
        e0 = ev.get(rec['notes'][0]['id'])
        if e0 is None or not in_sel(e0, sel):
            continue
        g = geometry(ctx, e0, e0['notes'][0]) if e0['notes'] else ('SKIPPED', 'rest')
        if len(g) == 2:
            continue
        sp = g[4]
        syls = _copy.deepcopy(rec['syllables'])
        LY.align(syls, sorted(notes, key=lambda d: d['x']), sp)
        for got, was in zip(syls, rec['syllables']):
            if not was.get('note'):
                continue
            e = ev.get(was['note'])
            if e is None:
                continue
            w = where(ctx, e)
            if got.get('note') == was['note']:
                items.append(qa.item('lyricpos', 'PASS', line=sid, syllable=was.get('text'), **w))
            else:
                items.append(qa.item('lyricpos', 'FLAGGED', kind='SYLLABLE-NOTE', must_resolve=True, line=sid,
                                     syllable=was.get('text'),
                                     reason=f'"{was.get("text")}" is bound to {was["note"]}, its place on the page fits '
                                            f'{got.get("note")}', **w))
    return qa.report('lyricpos', RULES['lyricpos'], ctx.sc, items, scope=_scope(sel), params={})


CHECKS = dict(verify=run_verify, accrules=run_accrules, seconds=run_seconds, hollowcheck=run_hollowcheck,
              tiecheck=run_tiecheck, align=run_align, extraheads=run_extraheads, boxes=run_boxes,
              lyricpos=run_lyricpos)
