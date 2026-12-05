"""Final-PDF review (3.0, P0-07): read the delivered PDF back and compare it with what it must contain.

usage: pdfreview.py check  job.json OUT.pdf [--manifest OUT.manifest.json] [--json REPORT]
       pdfreview.py tiles  job.json OUT.pdf [--with OTHER.pdf ...] [--images DIR] [--dpi 150]   # images to look at
       pdfreview.py visual job.json OUT.pdf --pages 4-17 --reviewer NAME [--images DIR] [--note TEXT]
       pdfreview.py status job.json OUT.pdf                         # programmatic + visual, exit 1 unless both pass

The check does not trust overlay.py's own log. It extracts the text the overlay ADDED to the source PDF (output
glyphs minus source glyphs), groups the glyphs into tokens, and compares them with lists rebuilt from the
reviewed data:
  labels   - every expected note name (score.json, the manifest's parts / bars, ties policy) is printed once,
             with the right name, near its own chord (inside the staff zone), in its voice's colour, and the
             chord's names keep their order (column: highest on top; row: ascending). Classes: missing_label,
             wrong_name, spurious_label, voice_colour, chord_order, ambiguous (a label nearer another labelled
             chord of the same voice on its staff than its own, with no leader line).
  texts    - every IPA of lyrics_final.json for the delivered parts is printed next to its syllable or in that
             page's "IPA m.N ..." / "Pron. m.N ..." footnote; every translation phrase is on its page, in its "譯 m.N" footnote or on
             the appendix pages overlay.py adds at the end of the file.
             Classes: missing_ipa, missing_translation, spurious_ipa.
  layout   - collisions between added texts (collision) and added text over printed ink (ink), font size below
             the style minimum (small_font), text outside the page (off_page).
Letter names are rebuilt here independently of music.label; other naming systems use music.label.
The visual part is recorded by a person (or the agent) after looking at the rendered pages (`tiles`); it is
bound to the PDF's sha and to each page image's hash - a new PDF needs a new look.
"""
import argparse, hashlib, json, os, subprocess, sys
from collections import defaultdict, Counter
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, binarize, die, write_json_atomic, parse_pages, EXIT_BLOCKED

ZONE = 5.0          # staff spaces, as overlay.ZONE
ZONE_TOL = 1.0      # tolerance on top of the zone (staff spaces)
DX_MAX = 10.0       # a label is matched to a chord at most this many staff spaces away horizontally
INK_MAX = 0.06      # fraction of a (tightened) text box that may be printed ink - grazing a stem is tolerated
COLL_MIN = 1.0      # px^2 of overlap between two tightened text boxes that counts as a collision
ACC_UNI = {0: '', 1: '♯', -1: '♭', 2: '𝄪', -2: '𝄫'}
ACC_ASCII = {0: '', 1: '#', -1: 'b', 2: 'x', -2: 'bb'}
REVIEW_VERSION = 1


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()[:16]


# ----------------------------------------------------------------------------- expected labels
def letter_name(step, alter, octave, naming):
    acc = ACC_ASCII if naming.get('accidentals') == 'ascii' else ACC_UNI
    return step + acc[alter] + (str(octave) if naming.get('octave') else '')


def expected_labels(job, sc, parts, mrange, naming, ties, only_voice=None):
    """-> {page: [chord(x, zone, d, rank, part, staff, key, notes=[(name, midi, id)])]} rebuilt from score.json"""
    import music
    from overlay import voice_ranks, keep_voice, sounding_shift, tonic_for
    ranks = voice_ranks(sc['events'])
    pmeta = {p['id']: p for p in sc['parts']}
    lay = defaultdict(list)
    for st in sc.get('layout', {}).get('staves', []):
        lay[(st['page'], st['part'], st['staff'])].append(st)
    pages, nopos = defaultdict(list), []
    for e in sc['events']:
        if e['rest'] or e['grace'] or (parts and e['part'] not in parts):
            continue
        if mrange and not mrange[0] <= e['measure'] <= mrange[1]:
            continue
        rank = ranks.get((e['part'], e['staff'], e['measure']), {}).get(e['voice'])
        if not keep_voice(rank, (only_voice or {}).get(e['part'])):
            continue
        notes = [n for n in e['notes'] if not n.get('unpitched')
                 and not (ties == 'first' and n.get('tie') in ('stop', 'continue'))]
        if not notes:
            continue
        boxed = [n for n in notes if n.get('src', {}).get('bbox')]
        nopos += [n['id'] for n in notes if not n.get('src', {}).get('bbox')]
        if not boxed:
            continue
        page = boxed[0]['src']['page']
        x = float(np.median([n['src']['bbox'][0] + n['src']['bbox'][2] / 2 for n in boxed]))
        ys = [n['src']['bbox'][1] for n in boxed] + [n['src']['bbox'][1] + n['src']['bbox'][3] for n in boxed]
        cand = [s for s in lay[(page, e['part'], e['staff'])] if s['left'] - 30 <= x <= s['right'] + 30]
        if not cand:
            nopos += [n['id'] for n in boxed]
            continue
        stv = min(cand, key=lambda s: abs(np.interp(x, [p[0] for p in s['lines'][2]], [p[1] for p in s['lines'][2]]) - np.mean(ys)))
        ly = [float(np.interp(x, [p[0] for p in ln], [p[1] for p in ln])) for ln in stv['lines']]
        d = (ly[4] - ly[0]) / 4
        tr = sounding_shift(dict(naming=naming), pmeta.get(e['part'], {}))
        tonic, mode = None, 'major'
        if naming['system'] in ('movable-do', 'jianpu'):
            tonic, mode = tonic_for(dict(naming=naming), sc, e)
        names = []
        for n in sorted(boxed, key=lambda n: -music.midi_number(n['step'], n['octave'], n['alter'])):
            st_, al_, oc_ = (music.transpose_pitch(n['step'], n['alter'], n['octave'], tr[1], tr[0]) if tr
                             else (n['step'], n['alter'], n['octave']))
            nm = (letter_name(st_, al_, oc_, naming) if naming['system'] == 'letter'
                  else music.label(st_, al_, oc_, naming, tonic, mode))
            names.append((nm, music.midi_number(st_, oc_, al_), n['id']))
        top, bot = min(ly[0], min(ys)), max(ly[4], max(ys))
        pages[page].append(dict(x=x, d=d, inner=(top, bot), zone=(top - (ZONE + ZONE_TOL) * d, bot + (ZONE + ZONE_TOL) * d),
                                rank=rank, part=e['part'], staff=e['staff'], stave=(stv['left'], round(ly[0])),
                                where=f"{e['part']} m{e['measure']} v{e['voice']}", eid=e['id'], notes=names))
    return pages, nopos


def expected_labels_cv(job, recs, parts, naming, ties, only_voice=None):
    """CV route (notes_final.json, no score.json): the same chord list as expected_labels, rebuilt from the staff
    records - one chord per (group, voice), tie continuations left out under ties=first. rc3: without it every
    label of a CV-route copy was 'spurious' and the copy could never be released."""
    import music
    from overlay import keep_voice
    from common import line_at, rect_to_orig
    pages = defaultdict(list)
    for st in recs:
        if parts and st['part'] not in parts:
            continue
        two = st.get('voices') == 2
        groups = defaultdict(list)
        for n in st['notes']:
            if n.get('tie_prev') and ties == 'first':
                continue
            rank = (n.get('voice', 1) - 1) if two else None
            if not keep_voice(rank, (only_voice or {}).get(st['part'])):
                continue
            groups[(n.get('group', n['x']), rank)].append(n)
        tonic, mode = None, 'major'
        if naming['system'] in ('movable-do', 'jianpu') and st.get('tonic'):
            tonic, mode = music.parse_name(st['tonic']), st.get('mode') or 'major'
        for (g, rank), ns in groups.items():
            x = float(np.median([n['x'] for n in ns]))
            a_, d = line_at(st['segs'], x)
            p = st['page']
            _, top = rect_to_orig(job, p, x, min(a_, min(n['y'] for n in ns) - 0.5 * st['s']))
            _, bot = rect_to_orig(job, p, x, max(a_ + 4 * d, max(n['y'] for n in ns) + 0.5 * st['s']))
            _, s_top = rect_to_orig(job, p, st.get('x0', x), a_)
            names = [(music.label(n['letter'], n['alter'], n['octave'], naming, tonic, mode), n['midi'], n['id'])
                     for n in sorted(ns, key=lambda n: -n['midi'])]
            pages[p].append(dict(x=x, d=d, inner=(top, bot), zone=(top - (ZONE + ZONE_TOL) * d, bot + (ZONE + ZONE_TOL) * d),
                                 rank=rank, part=st['part'], staff=st.get('staff'), stave=(st['sid'],),
                                 where=st['sid'], eid=ns[0]['id'], notes=names))
    return pages, []


# ----------------------------------------------------------------------------- added glyphs -> tokens
class PxMap:
    """PDF user space (pdfplumber, top-left origin of the page box) -> pixels of work/pages/p-NNN.png"""
    def __init__(self, info, page_h):
        self.l, self.b, self.r, self.t = info['crop']
        self.rot = info['rotate']
        Wu, Hu = self.r - self.l, self.t - self.b
        self.k = (Hu if self.rot in (90, 270) else Wu) / info['img_w']
        self.Wu, self.Hu, self.page_h = Wu, Hu, page_h

    def pt(self, x, ytop):
        u, v = x - self.l, (self.page_h - ytop) - self.b          # PDF user space relative to the crop box
        k = self.k
        if self.rot == 0:
            return u / k, (self.Hu - v) / k
        if self.rot == 90:
            return v / k, u / k
        if self.rot == 180:
            return (self.Wu - u) / k, v / k
        return (self.Hu - v) / k, (self.Wu - u) / k

    def box(self, x0, top, x1, bottom):
        a, b = self.pt(x0, top), self.pt(x1, bottom)
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def _key(c):
    return (c['text'], round(c['x0'], 1), round(c['top'], 1), round(c['size'], 1))


def _col(c):
    v = c.get('non_stroking_color')
    if v is None:
        return None
    v = tuple(v) if isinstance(v, (list, tuple)) else (v,)
    if len(v) == 1:
        v = v * 3
    return tuple(round(float(q), 2) for q in v[:3])


def added_chars(out_pdf, src_pdf, page_numbers):
    """{page: [char]} glyphs present in OUT but not on the same source page (multiset difference)"""
    import pdfplumber
    res = {}
    with pdfplumber.open(out_pdf) as po, pdfplumber.open(src_pdf) as ps:
        for i, p in enumerate(page_numbers):
            pg = po.pages[i]
            src = Counter(_key(c) for c in ps.pages[p - 1].chars)
            add = []
            for c in pg.chars:
                k = _key(c)
                if src[k]:
                    src[k] -= 1
                    continue
                add.append(dict(c, col=_col(c)))
            lines = [dict(x0=l_['x0'], x1=l_['x1'], top=l_['top'], bottom=l_['bottom'],
                          col=_col(dict(non_stroking_color=l_.get('stroking_color')))) for l_ in pg.lines]
            res[p] = dict(chars=add, lines=lines, height=float(pg.height), width=float(pg.width))
    return res


def tokens(chars, pm, kinds):
    """glyphs of one drawn string -> one token. Consecutive in the content stream, same colour, on one line,
    touching (a note name and its accidental are two strings 0.2 pt apart: they form one token)."""
    toks, cur = [], None
    for c in chars:
        kind = kinds(c)
        if kind is None:
            cur = None
            continue
        bx = pm.box(c['x0'], c['top'], c['x1'], c['bottom'])
        gap_ok = (cur is not None and cur['kind'] == kind and cur['col'] == c['col']
                  and abs(c['x0'] - cur['_x1']) <= 0.25 * c['size'] and abs(c['bottom'] - cur['_bot']) <= 0.4 * c['size'] + 1.6)
        if gap_ok:
            cur['text'] += c['text']
            cur['box'] = (min(cur['box'][0], bx[0]), min(cur['box'][1], bx[1]), max(cur['box'][2], bx[2]), max(cur['box'][3], bx[3]))
            cur['_x1'] = c['x1']
            if c['text'] not in ACC_UNI.values():
                cur['size'] = max(cur['size'], c['size']) if cur['size'] else c['size']
            cur['tight'].append(_tight(bx, c))
            continue
        cur = dict(kind=kind, col=c['col'], text=c['text'], box=bx, size=round(c['size'], 2), _x1=c['x1'],
                   _bot=c['bottom'], tight=[_tight(bx, c)])
        toks.append(cur)
    for t in toks:
        t['text'] = t['text'].strip() if t['kind'] != 'label' else t['text'].replace(' ', '')
        t['cx'] = (t['box'][0] + t['box'][2]) / 2
        t['cy'] = (t['box'][1] + t['box'][3]) / 2
    return [t for t in toks if t['text']]


def _tight(bx, c):
    """the inked part of a glyph box: pdfminer boxes span the whole em (ascent + descent), so two lines of a
    label column touch; keep the middle 70 % vertically and 90 % horizontally"""
    w, h = bx[2] - bx[0], bx[3] - bx[1]
    if c['text'].isspace():
        return None
    return (bx[0] + 0.05 * w, bx[1] + 0.15 * h, bx[2] - 0.05 * w, bx[3] - 0.15 * h)


# ----------------------------------------------------------------------------- the check
def _close(a, b, tol=0.06):
    return a is not None and b is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def review(job, out_pdf, man, sc=None, lyr=None, tr=None):
    """-> dict(problems=[...], stats=...). Pure function of the files - used by overlay.py before a release
    and by `pdfreview.py check` on a delivered copy."""
    style = job.get('style', {})
    c1, c2 = tuple(style.get('color', [0.0, 0.33, 0.85])), tuple(style.get('color2', [0.78, 0.30, 0.0]))
    ci, ct = tuple(style.get('ipa_color', [0.55, 0.0, 0.45])), tuple(style.get('translation_color', [0.0, 0.45, 0.25]))
    min_size = style.get('min_size', 5.0)
    info = json.load(open(wpath(job, 'page_info.json')))
    src_pdf = job['pdf']
    from pypdf import PdfReader
    n_src = len(PdfReader(src_pdf).pages)
    pages = man['source_pages'] if isinstance(man.get('source_pages'), list) else list(range(1, n_src + 1))
    layers = man.get('layers', {})
    parts = man.get('parts') or []
    mr = man.get('measures')
    mrange = tuple(int(x) for x in mr.split('-')) if mr and mr != 'all' else None
    naming = man.get('naming') or job['naming']
    problems = []

    def P(cls, page, where, **kw):
        problems.append(dict(cls=cls, page=page, where=where, **kw))

    added = added_chars(out_pdf, src_pdf, pages)

    def kind(c):
        col = c['col']
        if _close(col, c1) or _close(col, c2):
            return 'label'
        if _close(col, ci):
            return 'ipa'
        if _close(col, ct):
            return 'translation'
        return 'other'

    exp = {}
    if layers.get('labels') and sc is None and man.get('cv_notes'):
        cvp = man['cv_notes'] if os.path.isabs(man['cv_notes']) else wpath(job, man['cv_notes'])
        exp, _ = expected_labels_cv(job, json.load(open(cvp)), parts, naming, man.get('ties', job['ties']),
                                    man.get('only_voice'))
    if layers.get('labels') and sc is not None:
        exp, nopos = expected_labels(job, sc, parts, mrange, naming, man.get('ties', job['ties']),
                                     man.get('only_voice'))
        for nid in nopos:
            P('missing_label', None, nid, detail='note has no notehead box')
    ipa_exp, tr_exp = defaultdict(list), defaultdict(list)
    if layers.get('ipa') and lyr:
        for sid_, rec in lyr.items():
            if sid_.startswith('_') or (parts and sid_.split('|')[0] not in parts):
                continue
            for k, syl in enumerate(rec.get('syllables', [])):
                # 3.0.0: the line SHOWN is the pronunciation line ('pron': English-reader respelling by default,
                # '' for English lyrics / vocables = nothing drawn); older files have only 'ipa'
                shown = syl['pron'] if 'pron' in syl else syl.get('ipa')
                if shown:
                    if mrange and syl.get('bar') is not None and not mrange[0] <= syl['bar'] <= mrange[1]:
                        continue
                    ipa_exp[rec['page']].append(dict(sid=sid_, k=k, ipa=shown, text=syl.get('text', ''),
                                                     x=syl.get('x'), bar=syl.get('bar'), s=rec.get('s', 20)))
    if layers.get('translation') and tr and lyr:
        for ph in tr.get('phrases', []):
            if not ph.get('translation'):
                continue
            sid_, _, k = ph['anchor'].rpartition('#')
            if parts and sid_.split('|')[0] not in parts or sid_ not in lyr:
                continue
            tr_exp[lyr[sid_]['page']].append(dict(anchor=ph['anchor'], text=ph['translation']))
    guide_text = None
    stats = Counter()
    for p in pages:
        if str(p) not in info:
            continue
        a = added[p]
        pm = PxMap(info[str(p)], a['height'])
        toks = tokens(a['chars'], pm, kind)
        stats['tokens'] += len(toks)
        img_w = info[str(p)]['img_w']
        # ---- labels
        chords = exp.get(p, [])
        labs = [t for t in toks if t['kind'] == 'label']
        # optimal one-to-one assignment of printed names to expected notes (same text only); cost = horizontal
        # distance to the chord + vertical distance outside the staff (labels sit just above / below it)
        from scipy.optimize import linear_sum_assignment
        slots = [(ci_, ni) for ci_, ch in enumerate(chords) for ni in range(len(ch['notes']))]
        got, used_t = {}, set()
        if slots and labs:
            BIG = 1e9
            M = np.full((len(slots), len(labs)), BIG)
            for si, (ci_, ni) in enumerate(slots):
                ch = chords[ci_]
                nm = ch['notes'][ni][0]
                for ti, t in enumerate(labs):
                    if t['text'] != nm:
                        continue
                    dx = abs(t['cx'] - ch['x'])
                    if dx > DX_MAX * ch['d'] or not ch['zone'][0] <= t['cy'] <= ch['zone'][1]:
                        continue
                    dy = max(0.0, ch['inner'][0] - t['cy'], t['cy'] - ch['inner'][1])
                    M[si, ti] = dx + dy
            r_, c_ = linear_sum_assignment(M)
            for si, ti in zip(r_, c_):
                if M[si, ti] < BIG:
                    got[slots[si]] = ti; used_t.add(ti)
        got = _refine(got, slots, chords, labs)
        stats['labels_expected'] += sum(len(ch['notes']) for ch in chords)
        stats['labels_found'] += len(got)
        miss = [(ci_, ni) for ci_, ch in enumerate(chords) for ni in range(len(ch['notes'])) if (ci_, ni) not in got]
        for ci_, ni in miss:
            ch = chords[ci_]
            nm, _, nid = ch['notes'][ni]
            near = [ti for ti, t in enumerate(labs) if ti not in used_t and abs(t['cx'] - ch['x']) <= 2.5 * ch['d']
                    and ch['zone'][0] <= t['cy'] <= ch['zone'][1]]
            if near:
                ti = min(near, key=lambda ti: abs(labs[ti]['cx'] - ch['x']))
                used_t.add(ti)
                P('wrong_name', p, ch['where'], note=nid, expected=nm, found=labs[ti]['text'])
            else:
                P('missing_label', p, ch['where'], note=nid, expected=nm)
        for ti, t in enumerate(labs):
            if ti not in used_t:
                P('spurious_label', p, f'x={t["cx"]:.0f} y={t["cy"]:.0f}', found=t['text'])
        by_chord = defaultdict(list)
        for (ci_, ni), ti in got.items():
            by_chord[ci_].append((ni, labs[ti]))
        leaders = [pm.box(l_['x0'], l_['top'], l_['x1'], l_['bottom']) for l_ in a['lines']]
        for ci_, lst in by_chord.items():
            ch = chords[ci_]
            want = c2 if ch['rank'] else c1
            for ni, t in lst:
                if not _close(t['col'], want):
                    P('voice_colour', p, ch['where'], note=ch['notes'][ni][2], expected='color2' if ch['rank'] else 'color')
            if len(lst) > 1:
                ys = [t['cy'] for _, t in lst]
                row = max(ys) - min(ys) < 0.5 * max(t['box'][3] - t['box'][1] for _, t in lst)
                order = [t['text'] for _, t in sorted(lst, key=lambda q: q[1]['cx'] if row else q[1]['cy'])]
                want_o = [nm for nm, _, _ in (reversed(ch['notes']) if row else ch['notes'])]
                want_o = [nm for nm in want_o if nm in order]
                if order != want_o:
                    P('chord_order', p, ch['where'], found=order, expected=want_o, chord_x=round(ch['x']), at=(round(lst[0][1]['cx']), round(lst[0][1]['cy'])))
            # the reader attaches a chord's names (a column, or a row) to the nearest chord of that colour on the
            # staff - unless a leader line shows the way
            gx = float(np.mean([t['cx'] for _, t in lst]))
            own = abs(gx - ch['x'])
            others = [abs(gx - o['x']) for o in chords if o is not ch and o['stave'] == ch['stave']
                      and bool(o['rank']) == bool(ch['rank']) and o['x'] != ch['x']]
            if others and min(others) + 0.5 < own and not any(_leader_near(t, leaders) for _, t in lst):
                P('ambiguous', p, ch['where'], found=[t['text'] for _, t in lst],
                  detail=f'names {own:.0f}px from their chord, {min(others):.0f}px from another',
                  at=(round(gx), round(lst[0][1]['cy'])), chord_x=round(ch['x']))
        # ---- texts
        ipas = [t for t in toks if t['kind'] == 'ipa']
        foot = ' '.join(t['text'] for t in ipas if t['text'].startswith(('IPA ', 'Pron. ')))
        used_ipa = set()
        for it in ipa_exp.get(p, []):
            hit = [ti for ti, t in enumerate(ipas) if it['ipa'] in t['text'] and not t['text'].startswith(('IPA ', 'Pron. '))
                   and it['x'] is not None and t['box'][0] - 3 * it['s'] <= it['x'] <= t['box'][2] + 3 * it['s']]
            if hit:
                used_ipa.update(hit)
                continue
            if (f'[{it["ipa"]}]' in foot or f'({it["ipa"]})' in foot) and (it['bar'] is None or f'm.{it["bar"]} ' in foot):
                continue
            P('missing_ipa', p, f'{it["sid"]}#{it["k"]}', expected=it['ipa'], text=it['text'])
        allipa = ' '.join(x['ipa'] for x in ipa_exp.get(p, []))
        for ti, t in enumerate(ipas):
            if ti not in used_ipa and not t['text'].startswith(('IPA ', 'Pron. ')) and t['text'] not in allipa:
                P('spurious_ipa', p, f'x={t["cx"]:.0f}', found=t['text'])
        stats['ipa_expected'] += len(ipa_exp.get(p, []))
        trs = ''.join(t['text'] for t in toks if t['kind'] == 'translation')
        trs = _norm(trs)
        for it in tr_exp.get(p, []):
            want = _norm(it['text'])
            if want in trs:
                stats['translation_on_page'] += 1
                continue
            if guide_text is None:
                guide_text = _norm(_pdf_text(out_pdf, first=len(pages)))     # the file's own appendix pages
            if want in guide_text:
                stats['translation_in_appendix'] += 1
                continue
            P('missing_translation', p, it['anchor'], expected=it['text'])
        # ---- layout: size, page, collisions, ink
        img = os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')
        from PIL import Image
        g = np.array(Image.open(img).convert('L'))
        ink = binarize(g)
        H, W = ink.shape
        for t in toks:
            if t['kind'] == 'other':
                continue
            lim = min_size * (0.85 if t['kind'] == 'ipa' else 1.0) - 0.05
            if t['size'] < lim:
                P('small_font', p, f'{t["kind"]} {t["text"][:20]}', size=t['size'], minimum=round(lim + 0.05, 2))
            bx = t['box']
            if bx[0] < 0 or bx[1] < 0 or bx[2] > W or bx[3] > H:
                P('off_page', p, f'{t["kind"]} {t["text"][:20]}')
            tot, inked = 0, 0
            for tb in t['tight']:
                if tb is None:
                    continue
                x0, y0, x1, y1 = (int(round(v)) for v in tb)
                x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
                if x1 > x0 and y1 > y0:
                    tot += (x1 - x0) * (y1 - y0)
                    inked += int(ink[y0:y1, x0:x1].sum())
            frac = inked / tot if tot else 0
            stats['ink_max'] = max(stats['ink_max'], round(frac, 3))
            if frac > INK_MAX:
                P('ink', p, f'{t["kind"]} {t["text"][:20]} x={t["cx"]:.0f} y={t["cy"]:.0f}', fraction=round(frac, 3))
        real = [t for t in toks if t['kind'] != 'other']
        for i in range(len(real)):
            for j in range(i + 1, len(real)):
                a_, b_ = real[i], real[j]
                if a_['box'][2] < b_['box'][0] or b_['box'][2] < a_['box'][0] or a_['box'][3] < b_['box'][1] or b_['box'][3] < a_['box'][1]:
                    continue
                ov = sum(_ov(x, y) for x in a_['tight'] for y in b_['tight'] if x and y)
                if ov > COLL_MIN:
                    P('collision', p, f'{a_["text"][:16]} / {b_["text"][:16]} x={a_["cx"]:.0f} y={a_["cy"]:.0f}', area=round(ov, 1))
    return dict(version=REVIEW_VERSION, pdf=os.path.abspath(out_pdf), pdf_sha=sha_file(out_pdf), problems=problems,
                classes=dict(Counter(q['cls'] for q in problems)), stats=dict(stats), ok=not problems)


def _refine(got, slots, chords, labs):
    """two chords with the same names (repeated chords) may trade identical tokens at equal cost; keep each chord's
    names together: swap identical tokens between chords while that shrinks the summed spread of the groups"""
    def spread(ci_, g):
        ts = [labs[ti] for (c, _), ti in g.items() if c == ci_]
        if len(ts) < 2:
            return 0.0
        mx, my = np.median([t['cx'] for t in ts]), np.median([t['cy'] for t in ts])
        return sum(abs(t['cx'] - mx) + abs(t['cy'] - my) for t in ts)
    keys = list(got)
    for _ in range(4):
        changed = False
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = keys[i], keys[j]
                if a[0] == b[0] or labs[got[a]]['text'] != labs[got[b]]['text']:
                    continue
                if abs(labs[got[a]]['cx'] - labs[got[b]]['cx']) > 400:
                    continue
                before = spread(a[0], got) + spread(b[0], got)
                g2 = dict(got); g2[a], g2[b] = got[b], got[a]
                if spread(a[0], g2) + spread(b[0], g2) + 1e-6 < before:
                    got = g2; changed = True
        if not changed:
            break
    return got


def _ov(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def _leader_near(t, leaders, pad=3):
    bx = t['box']
    for l_ in leaders:
        for (x, y) in ((l_[0], l_[1]), (l_[2], l_[3]), (l_[0], l_[3]), (l_[2], l_[1])):
            if bx[0] - pad <= x <= bx[2] + pad and bx[1] - pad <= y <= bx[3] + pad:
                return True
    return False


def _norm(text):
    """compare texts without spaces and punctuation: the guide prints a line's translation with its own
    punctuation (、 vs ，) where the score carries the same words as phrase glosses"""
    import unicodedata
    return ''.join(ch for ch in text if not ch.isspace() and not unicodedata.category(ch).startswith('P'))


def _pdf_text(path, first=0):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return ''.join(''.join(c['text'] for c in pg.chars) for pg in pdf.pages[first:])


def manifest_for(out_pdf):
    base = out_pdf[:-4] if out_pdf.endswith('.pdf') else out_pdf
    for cand in (base + '.manifest.json',):
        if os.path.exists(cand):
            return cand
    return None


def load_inputs(job, man):
    from score import load
    sc = load(man['score']) if man.get('score') and os.path.exists(man['score']) else None
    lyr = json.load(open(wpath(job, 'lyrics_final.json'))) if man.get('layers', {}).get('ipa') or man.get('layers', {}).get('translation') else None
    trp = wpath(job, 'translation.json')
    tr = json.load(open(trp)) if man.get('layers', {}).get('translation') and os.path.exists(trp) else None
    return sc, lyr, tr


def review_dir(job):
    d = wpath(job, 'pdfreview')
    os.makedirs(d, exist_ok=True)
    return d


def record_path(job, out_pdf):
    return os.path.join(review_dir(job), os.path.basename(out_pdf) + '.json')


def render_pages(out_pdf, pages_idx, dest, dpi=150):
    os.makedirs(dest, exist_ok=True)
    res = {}
    for i in pages_idx:
        stem = os.path.join(dest, f'p-{i:03d}')
        subprocess.run(['pdftoppm', '-f', str(i), '-l', str(i), '-singlefile', '-r', str(dpi), '-png', out_pdf, stem], check=True)
        res[i] = stem + '.png'
    return res


def pages_with_content(rep_or_added):
    return sorted(rep_or_added)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['check', 'tiles', 'visual', 'status'])
    ap.add_argument('job'); ap.add_argument('pdf')
    ap.add_argument('--manifest', default=''); ap.add_argument('--json', default='')
    ap.add_argument('--dpi', type=int, default=150)
    ap.add_argument('--pages', default=''); ap.add_argument('--reviewer', default=''); ap.add_argument('--note', default='')
    ap.add_argument('--with', dest='with_', nargs='*', default=[], help='tiles: more copies whose added layers are combined')
    ap.add_argument('--images', default='', help='tiles / visual: the folder of page images')
    a = ap.parse_args()
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    pdf = a.pdf if os.path.isabs(a.pdf) else os.path.join(root, a.pdf)
    mpath = a.manifest or manifest_for(pdf)
    if not mpath:
        die(f'no manifest next to {pdf} (give --manifest)')
    man = json.load(open(mpath))
    is_guide = man.get('kind') == 'guide'
    if man.get('kind') in ('midi', 'audio', 'musicxml') or (is_guide and a.cmd == 'check'):
        die(f'{os.path.basename(pdf)} is a {man.get("kind")} output: pdfreview checks the annotated score copies '
            f'(names / text); the guide\'s text is checked by guide.py\'s own readback (its pages still need '
            f'tiles + visual)')
    rec_p = record_path(job, pdf)
    rec = json.load(open(rec_p)) if os.path.exists(rec_p) else {}
    cur_sha = sha_file(pdf)
    if a.cmd == 'check':
        sc, lyr, tr = load_inputs(job, man)
        rep = review(job, pdf, man, sc, lyr, tr)
        if rec.get('pdf_sha') != cur_sha:
            rec = {}
        rec.update(pdf_sha=cur_sha, programmatic=dict(ok=rep['ok'], classes=rep['classes'], stats=rep['stats'],
                                                       problems=rep['problems'][:300], version=REVIEW_VERSION))
        write_json_atomic(rec_p, rec, indent=1)
        if a.json:
            write_json_atomic(a.json, rep, indent=1)
        print(f'{"PASS" if rep["ok"] else "FAIL"}: {os.path.relpath(pdf, root)} stats {rep["stats"]} problems {rep["classes"]}')
        for q in rep['problems'][:25]:
            print('  ', q)
        sys.exit(0 if rep['ok'] else EXIT_BLOCKED)
    from pypdf import PdfReader
    n = len(PdfReader(pdf).pages)
    if a.cmd == 'tiles':
        # one image per output page; with --with, the added layers of several copies (e.g. the five voice parts)
        # are combined onto one page image so a person looks at every page once, not once per copy
        sel = parse_pages(a.pages, n) if a.pages else (list(range(1, n + 1)) if is_guide else content_pages(job, pdf, man))
        pdfs = [pdf] + [x if os.path.isabs(x) else os.path.join(root, x) for x in a.with_]
        dest = a.images or os.path.join(review_dir(job), os.path.basename(pdf)[:-4] + ('+%d' % (len(pdfs) - 1) if a.with_ else ''))
        os.makedirs(dest, exist_ok=True)
        import tempfile
        from PIL import Image, ImageChops
        tm = dict(pdfs={os.path.abspath(x): sha_file(x) for x in pdfs}, dpi=a.dpi, pages={})
        with tempfile.TemporaryDirectory() as td:
            src_imgs = render_pages(job['pdf'], [_src_page(man, i, job) for i in sel if _src_page(man, i, job)], os.path.join(td, 'src'), a.dpi) if a.with_ and not is_guide else {}
            for k, x in enumerate(pdfs):
                imgs = render_pages(x, sel, os.path.join(td, str(k)), a.dpi)
                for i, path in imgs.items():
                    target = os.path.join(dest, f'p-{i:03d}.png')
                    im = Image.open(path).convert('RGB')
                    if k == 0:
                        im.save(target)
                        continue
                    sp = _src_page(man, i, job)
                    if not sp or sp not in src_imgs:
                        continue
                    base = Image.open(target).convert('RGB')
                    src_im = Image.open(src_imgs[sp]).convert('RGB')
                    diff = ImageChops.difference(im, src_im).convert('L').point(lambda v: 255 if v > 40 else 0)
                    base.paste(im, (0, 0), diff)
                    base.save(target)
        import qa
        for i in sel:
            tm['pages'][str(i)] = qa.file_sha(os.path.join(dest, f'p-{i:03d}.png'))
        write_json_atomic(os.path.join(dest, 'tiles.json'), tm, indent=1)
        print(f'{len(sel)} page images in {dest}')
        return
    if a.cmd == 'visual':
        if not a.reviewer or not a.pages:
            die('visual needs --pages (the pages you looked at) and --reviewer')
        sel = parse_pages(a.pages, n)
        dest = a.images or os.path.join(review_dir(job), os.path.basename(pdf)[:-4])
        tp = os.path.join(dest, 'tiles.json')
        tm = json.load(open(tp)) if os.path.exists(tp) else {}
        if tm.get('pdfs', {}).get(os.path.abspath(pdf)) != cur_sha:
            die(f'the images in {dest} were not rendered from this PDF (run pdfreview.py tiles; a new PDF needs a new look)')
        import qa
        for i in sel:
            ip = os.path.join(dest, f'p-{i:03d}.png')
            if not os.path.exists(ip) or tm['pages'].get(str(i)) != qa.file_sha(ip):
                die(f'page {i}: no image from tiles, or it changed since')
        if rec.get('pdf_sha') != cur_sha:
            rec = dict(pdf_sha=cur_sha)
        vis = rec.setdefault('visual', {})
        for i in sel:
            vis[str(i)] = dict(image=os.path.relpath(os.path.join(dest, f'p-{i:03d}.png'), root),
                               image_sha=tm['pages'][str(i)], reviewer=a.reviewer, at=qa.now(), note=a.note)
        write_json_atomic(rec_p, rec, indent=1)
        print(f'visual review recorded for pages {sel}')
        return
    # status
    probs = []
    if rec.get('pdf_sha') != cur_sha:
        probs.append('no review of this PDF (sha changed or never checked): run pdfreview.py check')
    else:
        prog = rec.get('programmatic')
        if not is_guide and (not prog or not prog.get('ok') or prog.get('version') != REVIEW_VERSION):
            probs.append(f'programmatic review not passed: {(prog or {}).get("classes")}')
        need = list(range(1, n + 1)) if is_guide else content_pages(job, pdf, man)
        vis = rec.get('visual', {})
        miss = [p for p in need if str(p) not in vis]
        if miss:
            probs.append(f'visual review missing for pages {miss}')
    print(('OK' if not probs else 'NOT REVIEWED') + f': {os.path.relpath(pdf, root)}')
    for q in probs:
        print('  ', q)
    sys.exit(0 if not probs else EXIT_BLOCKED)


def _src_page(man, i, job):
    """output page i (1-based) -> source page, None for appendix pages"""
    if isinstance(man.get('source_pages'), list):
        return man['source_pages'][i - 1] if i <= len(man['source_pages']) else None
    from pypdf import PdfReader
    return i if i <= len(PdfReader(job['pdf']).pages) else None


def content_pages(job, pdf, man):
    """output page numbers (1-based in OUT) that carry added text: those need a visual look"""
    from pypdf import PdfReader
    pages = man['source_pages'] if isinstance(man.get('source_pages'), list) else list(range(1, len(PdfReader(job['pdf']).pages) + 1))
    added = added_chars(pdf, job['pdf'], pages)
    info = json.load(open(wpath(job, 'page_info.json')))
    out = []
    for i, p in enumerate(pages):
        if str(p) in info and any(c['col'] is not None for c in added[p]['chars']):
            out.append(i + 1)
    n_out = len(PdfReader(pdf).pages)
    return out + list(range(len(pages) + 1, n_out + 1))          # appendix pages added by overlay.py


if __name__ == '__main__':
    main()
