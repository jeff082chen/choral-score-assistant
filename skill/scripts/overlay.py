"""Write note labels (and optional IPA / translation lines) onto the ORIGINAL PDF as a vector text layer.

usage: overlay.py job.json OUT.pdf (--score work/score.json | --notes notes_final.json) [--parts "P4,P5"]
                  [--below "P5:2"] [--lyrics lyrics_final.json] [--translation translation.json]
                  [--accept accepted_conflicts.json] [--draft] [--release final|checked] [--report work/layout_report.json]
Label sources (one per run, they never disagree because both come from reviewed data):
  --score  score.json notes linked to their notehead box (OMR route, all parts incl. piano chords)
  --notes  notes_final.json from detect.py + apply.py (CV route)
Placement: every chord gets ONE column of labels (highest pitch on top) above its staff (or below with --below
"PART:STAFF", e.g. the piano left hand); single-voice staves fall back to the other side, then to one ascending
line ("G B C E"), then to the space left of the heads. A staff with two voices in a bar (B1/B2 divisi, piano inner voice): the
upper voice is labelled above the staff, the lower voice below it in style.color2; --only-voice "B=lower" labels
just one of them (unison bars are always labelled). Candidate heights step away from the staff; a candidate is accepted only
if it overlaps no earlier label and no ink of the page (notes, beams, dynamics, lyrics), else the font steps down
to style.min_size. If nothing fits the label is NOT drawn (it would cover music) and is listed as a layout
conflict; with conflicts the copy is not formal (exit 1) unless the user accepted them (--accept); --draft writes
a stamped NAME.DRAFT.pdf. Release (2.2/2.3): the gate of qa.py - --release final (every bar reviewed) or checked
(risk bars + random sample, NAME.CHECKED.pdf, stamped). Tie continuations are skipped when
job "ties" == "first". The original page content is untouched; only a text layer is merged on top.
"""
import argparse, json, os, sys
from collections import defaultdict
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader, PdfWriter
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from common import (load_job, wpath, line_at, find_font, register_text_font, binarize, rect_to_orig, die,
                    write_json_atomic, EXIT_BLOCKED)
import music

DJ = '/usr/share/fonts/truetype/dejavu/'
ZONE = 5.0      # labels stay within this many staff spaces of their own staff (or its outermost notehead)
LBL_STATS = {}  # per run: expected labels, tie continuations omitted by the "first" policy, unreviewed events


class PageMap:
    """pixel of work/pages/p-NNN.png (as displayed) -> PDF user space, honouring CropBox and /Rotate."""
    def __init__(self, info):
        self.l, self.b, self.r, self.t = info['crop']
        self.rot = info['rotate']
        Wu, Hu = self.r - self.l, self.t - self.b
        disp_w = Hu if self.rot in (90, 270) else Wu
        self.k = disp_w / info['img_w']
        self.Wu, self.Hu = Wu, Hu

    def __call__(self, X, Y):
        X, Y = X * self.k, Y * self.k
        if self.rot == 0:
            u, v = X, self.Hu - Y
        elif self.rot == 90:
            u, v = Y, X
        elif self.rot == 180:
            u, v = self.Wu - X, Y
        else:
            u, v = self.Wu - Y, self.Hu - X
        return self.l + u, self.b + v


def draw_text(c, pm, X, Y, text, font, size):
    u, v = pm(X, Y)
    c.saveState()
    c.translate(u, v)
    if pm.rot:
        c.rotate(pm.rot)
    c.setFont(font, size)
    c.drawString(0, 0, text)
    c.restoreState()


def draw_raster(c, pm, X, Y, text, font_path, size, color):
    from PIL import ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    scale = 8
    f = ImageFont.truetype(font_path, int(size * scale))
    l, t, r, b = f.getbbox(text)
    im = Image.new('RGBA', (r + 4, int(size * scale * 1.3)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), text, font=f, fill=tuple(int(255 * v) for v in color) + (255,))
    w_pt, h_pt = im.width / scale, im.height / scale
    u, v = pm(X, Y)
    c.saveState(); c.translate(u, v)
    if pm.rot:
        c.rotate(pm.rot)
    asc = f.getmetrics()[0] / scale
    c.drawImage(ImageReader(im), 0, -h_pt + asc, w_pt, h_pt, mask='auto')
    c.restoreState()


SOFT_INK = 0.03     # binarised-ink share a text box may cover (review limit 0.06 on tight glyph boxes)


class Placer:
    """collision-aware placement on one page (pixel space of the original page image)"""
    def __init__(self, ink, dark=None):
        self.ink = ink
        self.boxes = []
        self.integral = np.pad(ink.astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        # clearly dark ink only (no paper shading / show-through of a photographed page): used by the text fallback
        self.dark = self.integral if dark is None else np.pad(dark.astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        self.H, self.W = ink.shape

    def ink_in(self, x0, y0, x1, y1, dark=False):
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(self.W, int(x1)), min(self.H, int(y1))
        if x1 <= x0 or y1 <= y0:
            return 1.0 if (x1 <= 0 or y1 <= 0 or x0 >= self.W or y0 >= self.H) else 0.0
        I = self.dark if dark else self.integral
        s = I[y1, x1] - I[y0, x1] - I[y1, x0] + I[y0, x0]
        return s / float((x1 - x0) * (y1 - y0))

    def free(self, x0, y0, x1, y1, pad=2, padx=2, inkx=1, thr=0.004, dark=False):
        """padx: horizontal gap to other labels - two labels side by side must not read as one"""
        if x0 < 0 or y0 < 0 or x1 > self.W or y1 > self.H:
            return False
        for q0, p0, q1, p1 in self.boxes:
            if not (x1 + padx < q0 or x0 - padx > q1 or y1 + pad < p0 or y0 - pad > p1):
                return False
        if self.ink_in(x0 - inkx, y0 - 1, x1 + inkx, y1 + 1, dark) >= thr:
            return False
        # rc4 (厝 real run): the dark mask (< 150) misses lightly printed hairpins and pencil shading that the
        # final-PDF review's adaptive binarisation does see (pdfreview INK_MAX 0.06 on the glyph boxes): a box
        # may hold at most SOFT_INK of binarised ink too, so placement and review judge the same pixels
        return not dark or self.ink_in(x0, y0, x1, y1) < SOFT_INK

    def take(self, box):
        self.boxes.append(box)

    def clear_path(self, xa, ya, xb, yb):
        """a hairline leader from (xa, ya) to (xb, yb) may not cross printed ink or another label"""
        for t in np.linspace(0.12, 0.92, 40):
            X, Y = xa + (xb - xa) * t, ya + (yb - ya) * t
            if self.ink_in(X - 1, Y - 1, X + 2, Y + 2, True) > 0:
                return False
            if any(q0 <= X <= q1 and p0 <= Y <= p1 for q0, p0, q1, p1 in self.boxes):
                return False
        return True

    def nearest(self, w, h, ax, ay, dxs, dys, thr=0.012, padx=2):
        """nearest free box of size w x h around anchor (ax, ay): offsets in pixels, cost |dy| + 0.6 |dx|"""
        for _, dx, dy in sorted((abs(dy) + 0.6 * abs(dx), dx, dy) for dx in dxs for dy in dys):
            bx = (ax - w / 2 + dx, ay + dy, ax + w / 2 + dx, ay + dy + h)
            if self.free(*bx, thr=thr, dark=True, padx=padx):    # photo/scan speckle: ~1% stray dark pixels tolerated
                return bx
        return None


def label_parts(text, system):
    if system == 'jianpu':
        return text, ''
    if system == 'letter':
        return text[:1], text[1:]
    core = text.rstrip('♯♭𝄪𝄫#bx')
    return core, text[len(core):]


# ----------------------------------------------------------------------------- label sources
def voice_ranks(events):
    """{(part, staff, measure): {voice: rank}} - rank 0 = highest-sounding voice of that staff in that bar.
    A staff bar with ONE voice gets rank None (shared by all singers of the staff, e.g. B1 and B2 in unison)."""
    pitches = defaultdict(lambda: defaultdict(list))
    for e in events:
        if not e['rest']:
            for n in e['notes']:
                pitches[(e['part'], e['staff'], e['measure'])][e['voice']].append(
                    music.midi_number(n['step'], n['octave'], n['alter']))
    out = {}
    for k, vs in pitches.items():
        if len(vs) < 2:
            out[k] = {v: None for v in vs}
        else:
            order = sorted(vs, key=lambda v: -np.mean(vs[v]))
            out[k] = {v: i for i, v in enumerate(order)}
    return out


def keep_voice(rank, want):
    """want: None | 'upper' | 'lower' ; unison bars (rank None) belong to everybody"""
    if want is None or rank is None:
        return True
    return (rank == 0) if want == 'upper' else (rank >= 1)


def sounding_shift(job, part):
    """(chromatic, diatonic) to add to a written pitch for its label, or None. 2.3: transposing instruments are
    labelled as WRITTEN by default (the label names the head it stands next to); job naming.transposing =
    "sounding" labels concert pitch (what the choir hears) and needs a recorded transposition."""
    if job['naming'].get('transposing', 'written') != 'sounding':
        return None
    t = part.get('transpose')
    if not t:
        if music.instrument_guess(part.get('name'))['transpose'] != (0, 0):
            die(f'naming.transposing = sounding: part {part.get("id")} ({part.get("name")}) has no recorded '
                'transposition - score.py op set_transpose first')
        return None
    return (int(t.get('chromatic', 0)), int(t.get('diatonic', 0))) if t.get('chromatic') or t.get('diatonic') else None


def labels_from_score(job, sc, parts, below, status=None, mrange=None, only_voice=None, above=()):
    """-> {page: [chord dict(x, head_top, head_bot, staff_top, staff_bot, d, below, rank, notes=[(text, midi, id)])]}
    Two voices on one staff: the upper voice is labelled above the staff, the lower voice below it, in a second
    colour - never one mixed column (a B1/B2 divisi read as one chord is unreadable)."""
    naming = job['naming']
    ranks = voice_ranks(sc['events'])
    pmeta = {p['id']: p for p in sc['parts']}
    only_voice = only_voice or {}
    lay = defaultdict(list)
    for st in sc.get('layout', {}).get('staves', []):
        lay[(st['page'], st['part'], st['staff'])].append(st)
    pages = defaultdict(list)
    missing = []
    unreviewed = LBL_STATS.setdefault('unreviewed', [])
    from score import attr_at, F
    for e in sc['events']:
        if e['rest'] or e['grace'] or (parts and e['part'] not in parts):
            continue
        if mrange and not mrange[0] <= e['measure'] <= mrange[1]:
            continue
        if status == 'reviewed':
            import qa
            if qa.review_state(sc, e, {'pitch'}) != 'reviewed':
                unreviewed.append(e['id'])
                continue
        elif status and e.get('status') != status:
            continue
        rank = ranks.get((e['part'], e['staff'], e['measure']), {}).get(e['voice'])
        if not keep_voice(rank, only_voice.get(e['part'])):
            continue
        unp = [n for n in e['notes'] if n.get('unpitched')]
        if unp:                                   # 2.3: percussion has no pitch name
            LBL_STATS['unpitched_not_labelled'] = LBL_STATS.get('unpitched_not_labelled', 0) + len(unp)
        notes = [n for n in e['notes'] if not n.get('unpitched')
                 and not (job['ties'] == 'first' and n.get('tie') in ('stop', 'continue'))]
        LBL_STATS['tie_omitted'] = LBL_STATS.get('tie_omitted', 0) + len(e['notes']) - len(unp) - len(notes)
        LBL_STATS['expected'] = LBL_STATS.get('expected', 0) + len(notes)
        if not notes:
            continue
        boxed = [n for n in notes if n.get('src', {}).get('bbox')]
        if len(boxed) < len(notes):
            missing += [n['id'] for n in notes if not n.get('src', {}).get('bbox')]
        if not boxed:
            continue
        page = boxed[0]['src']['page']
        xs = [n['src']['bbox'][0] + n['src']['bbox'][2] / 2 for n in boxed]
        x = float(np.median(xs))
        cand = [s for s in lay[(page, e['part'], e['staff'])] if s['left'] - 30 <= x <= s['right'] + 30]
        if not cand:
            missing += [n['id'] for n in boxed]
            continue
        ys = [n['src']['bbox'][1] for n in boxed] + [n['src']['bbox'][1] + n['src']['bbox'][3] for n in boxed]
        stv = min(cand, key=lambda s: abs(np.interp(x, [p[0] for p in s['lines'][2]], [p[1] for p in s['lines'][2]]) - np.mean(ys)))
        ly = [float(np.interp(x, [p[0] for p in ln], [p[1] for p in ln])) for ln in stv['lines']]
        tonic, mode = None, 'major'
        if naming['system'] in ('movable-do', 'jianpu'):
            tonic, mode = tonic_for(job, sc, e)
        txt = []
        tr = sounding_shift(job, pmeta.get(e['part'], {}))
        for n in sorted(boxed, key=lambda n: -music.midi_number(n['step'], n['octave'], n['alter'])):
            st_, al_, oc_ = (music.transpose_pitch(n['step'], n['alter'], n['octave'], tr[1], tr[0]) if tr
                             else (n['step'], n['alter'], n['octave']))
            txt.append((music.label(st_, al_, oc_, naming, tonic, mode), music.midi_number(st_, oc_, al_), n['id']))
        auto_below = (pmeta.get(e['part'], {}).get('staves', 1) > 1 and e['staff'] == pmeta[e['part']]['staves']
                      and f"{e['part']}:{e['staff']}" not in above)
        is_below = (rank >= 1) if rank is not None else (f"{e['part']}:{e['staff']}" in below or auto_below)
        pages[page].append(dict(x=x, head_top=min(ys), head_bot=max(ys), staff_top=ly[0], staff_bot=ly[4],
                                forced_below=f"{e['part']}:{e['staff']}" in below or auto_below,
                                head_l=min(n['src']['bbox'][0] for n in boxed),
                                head_r=max(n['src']['bbox'][0] + n['src']['bbox'][2] for n in boxed),
                                d=(ly[4] - ly[0]) / 4, below=is_below, rank=rank, notes=txt,
                                where=f"{e['part']} m{e['measure']} v{e['voice']}"))
    return pages, missing


VOICE_ABBR = {'soprano': 'S', 'mezzo-soprano': 'Mz', 'mezzo': 'Mz', 'alto': 'A', 'contralto': 'A', 'tenor': 'T',
              'baritone': 'Bar', 'bass': 'B', 'piano': 'Pno', 'organ': 'Org'}


def part_abbrs(parts):
    """footnote names of the parts: the usual choir abbreviations ("Bass 2" -> "B2"), and never one name for two
    parts (3.0 rc3 visual review: Baritone and Bass were both "B")"""
    import re
    names = {pp['id']: (pp.get('name') or pp['id']).strip() for pp in parts}
    out = {}
    for pp in parts:
        m = re.match(r'^(.*?)[\s.]*(\d+|I{1,3}|IV)?$', names[pp['id']])
        base, num = (m.group(1) or names[pp['id']]), (m.group(2) or '')
        out[pp['id']] = pp.get('abbr') or (VOICE_ABBR.get(base.lower()) or base[:1]) + num
    for cut in (3, None):
        seen = defaultdict(list)
        for pid, ab in out.items():
            seen[ab].append(pid)
        for ab, pids in seen.items():
            if len(pids) > 1:
                for pid in pids:
                    out[pid] = names[pid][:cut] if cut else names[pid]
    return out


def tonic_for(job, sc, e):
    tm = job['naming'].get('tonic_map')            # [[measure_index, "Eb", "major"], ...] - must be confirmed
    if not tm:
        die('movable-do / jianpu need naming.tonic_map [[measure, "tonic", "major|minor"], ...] in job.json: '
            'a key signature is not a key (relative minor, modulations, modes)')
    cur = None
    for m, t, md in sorted(tm, key=lambda q: q[0]):
        if e['measure'] >= m:
            cur = (t, md)
    t, md = cur or (tm[0][1], tm[0][2])
    return music.parse_name(t), md


def labels_from_notes(job, recs, parts, below, only_voice=None):
    naming = job['naming']
    pages, missing = defaultdict(list), []
    only_voice = only_voice or {}
    for st in recs:
        if parts and st['part'] not in parts:
            continue
        two = st.get('voices') == 2
        groups = defaultdict(list)
        for n in st['notes']:
            if n.get('tie_prev') and job['ties'] == 'first':
                continue
            rank = (n.get('voice', 1) - 1) if two else None
            if not keep_voice(rank, only_voice.get(st['part'])):
                continue
            groups[(n.get('group', n['x']), rank)].append(n)
        s = st['s']
        for g, ns in groups.items():
            x = float(np.median([n['x'] for n in ns]))
            a, d = line_at(st['segs'], x)
            tonic, mode = None, 'major'
            if naming['system'] in ('movable-do', 'jianpu'):
                t = st.get('tonic')
                if not t:
                    die(f'{st["sid"]}: movable-do / jianpu need an explicit "tonic" (and "mode") on every target')
                tonic, mode = music.parse_name(t), st.get('mode') or 'major'
            txt = [(music.label(n['letter'], n['alter'], n['octave'], naming, tonic, mode), n['midi'], n['id'])
                   for n in sorted(ns, key=lambda n: -n['midi'])]
            # rect -> original pixels
            p = st['page']
            _, top = rect_to_orig(job, p, x, a)
            _, bot = rect_to_orig(job, p, x, a + 4 * d)
            _, ht = rect_to_orig(job, p, x, min(n['y'] for n in ns) - 0.5 * s)
            _, hb = rect_to_orig(job, p, x, max(n['y'] for n in ns) + 0.5 * s)
            rank = g[1]
            pages[p].append(dict(x=x, head_top=ht, head_bot=hb, staff_top=top, staff_bot=bot, d=d,
                                 head_l=min(n['l'] for n in ns),
                                 below=(rank >= 1) if rank is not None else f"{st['part']}" in below, rank=rank,
                                 notes=txt, where=st['sid']))
    return pages, missing


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('out')
    ap.add_argument('--score', default=''); ap.add_argument('--notes', default='')
    ap.add_argument('--parts', default=''); ap.add_argument('--below', default='')
    ap.add_argument('--above', default='', help='"Pno:2": keep labels of this staff above it (2.3: the LOWEST staff of '
                    'a multi-staff part - piano left hand, organ pedal - is labelled below by default)')
    ap.add_argument('--lyrics', default=''); ap.add_argument('--translation', default='')
    ap.add_argument('--no-labels', action='store_true', help='IPA / translation copy without note names')
    ap.add_argument('--all-pages', action='store_true', help='keep every page of the source PDF (default: the job pages)')
    ap.add_argument('--glosses', default='inline', choices=['inline', 'fit', 'appendix'],
                    help='in-score translation: inline = every phrase gloss must fit (else conflict); fit = a gloss '
                         'with no free space goes to the page footnote ("譯 m.N ..."), else to appendix pages at the end '
                         'of this file (3.0: verbatim, page / bar / part); appendix = all glosses on those appendix '
                         'pages. IPA is never optional.')
    ap.add_argument('--accept', default='', help='JSON list of layout conflicts the USER accepted (page, where, labels, '
                    'accepted_by, reason); only these may be missing from a formal copy')
    ap.add_argument('--allow-conflicts', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--draft', action='store_true', help='write NAME.DRAFT.pdf (stamped) when a release gate fails; '
                    'without it a failed gate writes nothing')
    ap.add_argument('--release', default='final', choices=['final', 'checked'],
                    help='score route: final = every labelled bar reviewed; checked = automated checks + risk bars + '
                         'a random sample (check.py sample), written as NAME.CHECKED.pdf with a stamped error bound')
    ap.add_argument('--manifest', default='')
    ap.add_argument('--report', default='')
    ap.add_argument('--only-status', default='', help='score route: label only events with this status (reviewed)')
    ap.add_argument('--measures', default='', help='score route: measure index range a-b')
    ap.add_argument('--input', default='', help='draw on this PDF instead of job.pdf (e.g. a first overlay pass)')
    ap.add_argument('--only-voice', default='', help='"B=lower,T=upper": label one voice of a divided staff '
                    '(bars where the staff has a single voice are always labelled)')
    a = ap.parse_args()
    job = load_job(a.job)
    style = job['style']
    if a.score and a.notes:
        die('give exactly one label source: --score score.json or --notes notes_final.json')
    F1, F2, F3 = 'LBL', 'ACC', 'IPA'
    pdfmetrics.registerFont(TTFont(F1, find_font([DJ + 'DejaVuSansCondensed-Bold.ttf', DJ + 'DejaVuSans-Bold.ttf'])))
    pdfmetrics.registerFont(TTFont(F2, find_font([DJ + 'DejaVuSans-Bold.ttf'])))
    pdfmetrics.registerFont(TTFont(F3, find_font([DJ + 'DejaVuSans.ttf'])))
    info = json.load(open(wpath(job, 'page_info.json')))
    parts = [p.strip() for p in a.parts.split(',') if p.strip()]
    below = {p.strip() for p in a.below.split(',') if p.strip()}
    # rc3: set on both routes - the CV route (--notes) reached the release with no measure range and crashed
    mr = tuple(int(x) for x in a.measures.split('-')) if a.measures else None
    if a.score:
        from score import load
        sc = load(a.score)
        from midi import resolve_parts
        if parts:
            parts = resolve_parts(sc, parts)
        # "--below Pno:2" may name the part or give its id
        below = {f'{resolve_parts(sc, [b.rsplit(":", 1)[0]])[0]}:{b.rsplit(":", 1)[1]}' if ':' in b else b for b in below}
        ov = {resolve_parts(sc, [k])[0]: v for k, v in (x.split('=') for x in a.only_voice.split(',') if x.strip())}
        if any(v not in ('upper', 'lower') for v in ov.values()):
            die('--only-voice values are upper or lower')
        above = {p.strip() for p in a.above.split(',') if p.strip()}
        above = {f'{resolve_parts(sc, [b.rsplit(":", 1)[0]])[0]}:{b.rsplit(":", 1)[1]}' for b in above if ':' in b}
        chords, missing = labels_from_score(job, sc, parts, below, a.only_status, mr, ov, above)
    elif a.notes:
        ov = dict(x.split('=') for x in a.only_voice.split(',') if x.strip())
        chords, missing = labels_from_notes(job, json.load(open(a.notes if os.path.isabs(a.notes) else wpath(job, a.notes))),
                                            parts, below, ov)
    else:
        chords, missing = {}, []
    if a.no_labels:              # the IPA / translation copy (v2.1 default: names and texts in separate copies)
        chords, missing = {}, []
    lyr = json.load(open(wpath(job, a.lyrics))) if a.lyrics else {}
    lyr_by_page = defaultdict(list)
    for sid_, rec in lyr.items():
        if not sid_.startswith('_') and (not parts or sid_.split('|')[0] in parts):   # one part's copy: its texts only
            rec['sid'] = sid_
            lyr_by_page[rec['page']].append(rec)
    tr_by_page = defaultdict(list)
    trfont = trraster = None
    if a.translation:
        if not lyr:
            die('--translation needs --lyrics (glosses are anchored to lyric syllables: "SID#k")')
        tr = json.load(open(wpath(job, a.translation)))
        items = [p_ for p_ in tr.get('phrases', []) if p_.get('translation')]
        lang = {'zh-tw': 'zh-tw', 'zh-hant': 'zh-tw', 'zh': 'zh-tw', 'zh-cn': 'zh-cn', 'ja': 'ja', 'ko': 'ko'}.get(
            tr.get('language', '').lower())
        trfont, trraster = register_text_font('TRN', ''.join(p_['translation'] for p_ in items),
                                              style.get('translation_font'), lang)
        if not trfont and not trraster:
            die('no font covers the translation text: set style.translation_font in job.json')
        for p_ in items:
            sid_, _, k = p_['anchor'].rpartition('#')
            rec = lyr.get(sid_)
            if parts and sid_.split('|')[0] not in parts:
                continue
            if not rec or int(k) >= len(rec['syllables']):
                die(f'translation anchor {p_["anchor"]} not found in {a.lyrics} (lyrics changed? re-run lyrics.py text)')
            tr_by_page[rec['page']].append(dict(sid=sid_, k=int(k), x0=rec['syllables'][int(k)]['x'] - 0.8 * rec['s'],
                                                rec=rec, text=p_['translation']))
        for pg, lst in tr_by_page.items():           # a gloss may run until the next gloss on the same staff
            lst.sort(key=lambda e: (e['sid'], e['x0']))
            for i, e in enumerate(lst):
                nxt = [q['x0'] for q in lst[i + 1:] if q['sid'] == e['sid']]
                e['xmax'] = nxt[0] - 0.5 * e['rec']['s'] if nxt else e['rec']['x1']
    reader = PdfReader(a.input or job['pdf'])
    tmp = a.out + '.overlay.tmp'
    c = canvas.Canvas(tmp)
    conflicts, placed_n, shrunk, moved, blocked = [], 0, 0, [], []
    deferred = []                                    # glosses left to the appendix (--glosses fit)
    margin_ipa = {}                                  # page -> IPA that found no room near its syllable
    margin_tr = {}                                   # page -> glosses that found no room near their phrase (fit)

    def _bar_of(syl):
        mi = None
        if syl.get('note') and a.score:
            try:
                mi = int(str(syl['note']).split('.m')[1].split('.')[0])
            except (IndexError, ValueError):
                mi = None
        return (sc['measures'][mi].get('number') or mi + 1) if mi is not None and mi < len(sc['measures']) else '?'

    def _trw(text, size):
        return (pdfmetrics.stringWidth(text, trfont, size) if trfont else
                __import__('PIL.ImageFont', fromlist=['x']).truetype(trraster, 64).getlength(text) / 64 * size)
    _pname = part_abbrs(sc['parts'] if a.score else [])
    rec_part_name = lambda sid_: _pname.get(sid_.split('|')[0], sid_.split('|')[0])
    size0, asize0, isize = style['size'], style['acc_size'], style['ipa_size']
    for pi, page in enumerate(reader.pages):
        p = pi + 1
        mb = page.mediabox
        c.setPageSize((float(mb.width), float(mb.height)))
        if str(p) in info and (chords.get(p) or lyr_by_page.get(p) or tr_by_page.get(p)):
            pm = PageMap(info[str(p)])
            ppp = 1 / pm.k                                     # pixels per PDF point
            gpage = np.array(Image.open(os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')).convert('L'))
            ink = binarize(gpage)
            P = Placer(ink, gpage < 150)
            c.setFillColorRGB(*style['color'])
            col2 = style.get('color2', [0.78, 0.30, 0.0])
            for ch in sorted(chords.get(p, []), key=lambda q: q['x']):
                c.setFillColorRGB(*(col2 if ch.get('rank') else style['color']))
                done = False
                sizes = [s_ for s_ in (size0, size0 * 0.9, size0 * 0.8) if s_ >= style['min_size']] or [size0]
                # a column (highest note on top) first; when no column fits, one line in ascending order
                # ("G B C E") - still one chord, still next to it
                modes = [('col', z) for z in sizes] + ([('row', sizes[-1])] if len(ch['notes']) > 1 else [])
                for mode, size in modes:
                    asize = asize0 * size / size0
                    items = []
                    seq = ch['notes'] if mode == 'col' else list(reversed(ch['notes']))
                    xo = 0.0
                    for text, midi, nid in seq:
                        main_, acc = label_parts(text, job['naming']['system'])
                        lw = pdfmetrics.stringWidth(main_, F1, size)
                        aw = pdfmetrics.stringWidth(acc, F2, asize) if acc else 0
                        tw = (lw + aw + (0.2 if acc else 0)) * ppp
                        items.append((main_, acc, lw, tw, xo if mode == 'row' else 0.0))
                        if mode == 'row':
                            xo += tw + 0.45 * size * ppp
                    lh = size * 0.95 * ppp
                    W = max(it[3] for it in items) if mode == 'col' else xo - 0.45 * size * ppp
                    Ht = lh * (len(items) if mode == 'col' else 1)
                    x0, x1 = ch['x'] - W / 2, ch['x'] + W / 2
                    d = ch['d']
                    below_first = ch['below']
                    if ch.get('rank') is None and not ch.get('forced_below'):
                        # single voice: the side nearer to the chord's own heads (a chord hanging below the staff
                        # is labelled below it, so the label sits next to the heads it names)
                        below_first = (ch['head_top'] + ch['head_bot']) / 2 > (ch['staff_top'] + ch['staff_bot']) / 2 + d
                    ch_below = below_first
                    if not ch_below:
                        base = min(ch['staff_top'], ch['head_top']) - 0.45 * d      # bottom of the column
                        boxes = [(x0, base - k * 0.5 * d - Ht, x1, base - k * 0.5 * d) for k in range(10)]
                    else:
                        base = max(ch['staff_bot'], ch['head_bot']) + 0.45 * d
                        boxes = [(x0, base + k * 0.5 * d, x1, base + k * 0.5 * d + Ht) for k in range(10)]
                    if ch.get('rank') is None:
                        # single-voice staff: the other side of the staff is the next choice (piano RH under a
                        # lyric line); divided staves keep their side so voices never mix again
                        if not ch_below:
                            ob = max(ch['staff_bot'], ch['head_bot']) + 0.45 * d
                            boxes += [(x0, ob + k * 0.5 * d, x1, ob + k * 0.5 * d + Ht) for k in range(8)]
                        else:
                            ob = min(ch['staff_top'], ch['head_top']) - 0.45 * d
                            boxes += [(x0, ob - k * 0.5 * d - Ht, x1, ob - k * 0.5 * d) for k in range(8)]
                    if mode == 'col':
                        # beside the chord, left of its heads (where a printed accidental would stand - checked
                        # for ink like every other candidate)
                        hl = ch.get('head_l', x0)
                        ymid = (ch['head_top'] + ch['head_bot']) / 2
                        for dx in (0.25 * d, 0.9 * d):
                            boxes.append((hl - dx - W, ymid - Ht / 2, hl - dx, ymid + Ht / 2))
                    # every label stays in its OWN staff's zone: a column pushed up under the lyrics of the staff
                    # above reads as belonging to that part (v2.0.0: piano chords looked like bass labels)
                    zt = min(ch['staff_top'], ch['head_top']) - ZONE * d
                    zb = max(ch['staff_bot'], ch['head_bot']) + ZONE * d
                    boxes = [bx for bx in boxes if bx[1] >= zt and bx[3] <= zb]
                    if mode == 'row':        # a wide line may slide sideways (a barline, a neighbour) but stays over its chord
                        boxes += [(bx[0] + f * W, bx[1], bx[2] + f * W, bx[3]) for f in (-0.2, 0.2) for bx in list(boxes)]
                    hit = next((bx for bx in boxes if P.free(*bx, padx=0.7 * d, inkx=1)), None)
                    if hit and mode == 'row':
                        # same height, other slide positions: keep the one with the most room around it
                        same = [bx for bx in boxes if abs(bx[1] - hit[1]) < 0.5 and P.free(*bx, padx=0.7 * d, inkx=1)]
                        hit = min(same, key=lambda bx: (P.ink_in(bx[0] - d, bx[1] - 0.3 * d, bx[2] + d, bx[3] + 0.3 * d),
                                                        abs((bx[0] + bx[2]) / 2 - ch['x'])))
                    if hit:
                        x0 = hit[0]
                        P.take(hit)
                        for k, (main_, acc, lw, tw, xoff) in enumerate(items):
                            yb = hit[1] + ((k + 1) if mode == 'col' else 1) * lh - 0.18 * lh
                            draw_text(c, pm, x0 + xoff, yb, main_, F1, size)
                            if acc:
                                draw_text(c, pm, x0 + xoff + (lw + 0.2) * ppp, yb, acc, F2, asize)
                        placed_n += len(items)
                        shrunk += size < size0 or mode == 'row'
                        done = True
                        break
                if not done:
                    # last resort (v2.1): the smallest column (then one ascending line) slides sideways inside the
                    # staff's own zone, nearest free spot first, joined to the chord by a hairline leader. Neither
                    # the label nor the leader may touch printed ink, so the music is still never covered.
                    size = sizes[-1]; asize = asize0 * size / size0; d = ch['d']
                    zt = min(ch['staff_top'], ch['head_top']) - ZONE * d
                    zb = max(ch['staff_bot'], ch['head_bot']) + ZONE * d
                    top_a = min(ch['staff_top'], ch['head_top']) - 0.45 * d
                    bot_b = max(ch['staff_bot'], ch['head_bot']) + 0.45 * d
                    sides = (-1, 1) if ch.get('rank') is None else ((1,) if ch_below else (-1,))
                    if ch.get('rank') is not None and not any(
                            q.get('rank') != ch.get('rank') and abs(q['staff_top'] - ch['staff_top']) < d
                            and abs(q['x'] - ch['x']) < 3 * d for q in chords.get(p, [])):
                        # v3.0 (rc3): where the other voice of a divided staff is silent (no chord of it within
                        # 3 spaces) the other side cannot mix the voices; the label keeps the voice's colour
                        sides = sides + (-sides[0],)
                    for shape in (('col', 'row') if len(ch['notes']) > 1 else ('col',)):
                        items = []; xo = 0.0
                        for text, midi, nid in (ch['notes'] if shape == 'col' else list(reversed(ch['notes']))):
                            main_, acc = label_parts(text, job['naming']['system'])
                            lw = pdfmetrics.stringWidth(main_, F1, size)
                            aw = pdfmetrics.stringWidth(acc, F2, asize) if acc else 0
                            tw = (lw + aw + (0.2 if acc else 0)) * ppp
                            items.append((main_, acc, lw, tw, xo if shape == 'row' else 0.0))
                            if shape == 'row':
                                xo += tw + 0.45 * size * ppp
                        lh = size * 0.95 * ppp
                        W = max(it[3] for it in items) if shape == 'col' else xo - 0.45 * size * ppp
                        Ht = lh * (len(items) if shape == 'col' else 1)
                        cands = []
                        for k in range(20):     # rc4 (厝 p.4 B m.6): quarter-space steps - a 1.2-space gap between
                            for side in sides:  # a beam and a hairpin was skipped by half-space steps
                                yy0 = (top_a - k * 0.25 * d - Ht) if side < 0 else (bot_b + k * 0.25 * d)
                                for dxs in np.arange(-6.0, 6.01, 0.25):
                                    bx = (ch['x'] + dxs * d - W / 2, yy0, ch['x'] + dxs * d + W / 2, yy0 + Ht)
                                    if bx[1] >= zt and bx[3] <= zb:
                                        cands.append((abs(dxs) + 0.175 * k, bx, side))
                        # v3.0 (rc3): a moved label must stay nearer to its own chord than to any other labelled
                        # chord of this staff, or it reads as the name of that neighbour
                        nbr = [q['x'] for q in chords.get(p, []) if q is not ch and abs(q['staff_top'] - ch['staff_top']) < d
                               and abs(q['x'] - ch['x']) > 0.5 * d]
                        for _, bx, side in sorted(cands, key=lambda t: t[0]):
                            cx_ = (bx[0] + bx[2]) / 2
                            if any(abs(cx_ - qx) < abs(cx_ - ch['x']) for qx in nbr):
                                continue
                            if not P.free(*bx, padx=0.4 * d, inkx=1):
                                continue
                            # the leader starts outside the staff: from a head inside the staff it otherwise had
                            # to cross staff lines, which counted as ink and blocked every spot (v2.2 try-and-error)
                            ya = (min(ch['head_top'], ch['staff_top']) - 0.3 * d) if side < 0 else \
                                 (max(ch['head_bot'], ch['staff_bot']) + 0.3 * d)
                            yb_ = bx[3] if side < 0 else bx[1]
                            far = abs((bx[0] + bx[2]) / 2 - ch['x']) > 0.9 * d
                            # v3.0 (rc3): the leader may also start just outside the heads on the label's side - from
                            # the chord centre it crossed the chord's own stem/flag (piano 16th chords, stem down on
                            # the left), which blocked every spot on that side
                            starts_ = [ch['x']]
                            if far:
                                xl_ = ch.get('head_l', ch['x']) - 0.2 * d; xr_ = ch.get('head_r', ch['x']) + 0.2 * d
                                starts_ += [xl_] if (bx[0] + bx[2]) / 2 < ch['x'] else [xr_]
                            xa_ = None
                            for xs_ in starts_:
                                xb_ = min(max(xs_, bx[0]), bx[2])
                                if not far or not any(ink[int(ya + (yb_ - ya) * t), int(xs_ + (xb_ - xs_) * t)]
                                                      for t in np.linspace(0.2, 0.9, 30)):
                                    xa_ = xs_
                                    break
                            if xa_ is None:
                                continue
                            P.take(bx)
                            for k2, (main_, acc, lw, tw, xoff) in enumerate(items):
                                yb2 = bx[1] + ((k2 + 1) if shape == 'col' else 1) * lh - 0.18 * lh
                                draw_text(c, pm, bx[0] + xoff, yb2, main_, F1, size)
                                if acc:
                                    draw_text(c, pm, bx[0] + xoff + (lw + 0.2) * ppp, yb2, acc, F2, asize)
                            if far:
                                (u0, v0), (u1, v1) = pm(xa_, ya), pm(xb_, yb_)
                                c.saveState(); c.setStrokeColorRGB(*(col2 if ch.get('rank') else style['color']))
                                c.setLineWidth(0.25); c.line(u0, v0, u1, v1); c.restoreState()
                            placed_n += len(items); shrunk += 1; done = True
                            moved.append(dict(page=p, where=ch['where'], x=round(ch['x']),
                                              labels=[t for t, _, _ in ch['notes']], leader=bool(far)))
                            break
                        if done:
                            break
                if not done and os.environ.get('CSA_DEBUG'):
                    print('DEBUG', ch['where'], 'x', round(ch['x']), 'below', ch.get('below'), 'rank', ch.get('rank'),
                          'staff', round(ch['staff_top']), round(ch['staff_bot']), 'heads', round(ch['head_top']), round(ch['head_bot']))
                    for bx in boxes[:12]:
                        lab = [q for q in P.boxes if not (bx[2] + 0.7 * ch['d'] < q[0] or bx[0] - 0.7 * ch['d'] > q[2]
                                                          or bx[3] + 2 < q[1] or bx[1] - 2 > q[3])]
                        print('   box', [round(v) for v in bx], 'ink', round(P.ink_in(bx[0] - 1, bx[1] - 1, bx[2] + 1, bx[3] + 1), 4),
                              'labels', [[round(v) for v in q] for q in lab][:2])
                if not done:
                    conflicts.append(dict(page=p, where=ch['where'], x=round(ch['x']), labels=[t for t, _, _ in ch['notes']],
                                          notes=[i for _, _, i in ch['notes']]))
            c.setFillColorRGB(*style['ipa_color'])
            ipa_bottom = {}
            for rec in lyr_by_page.get(p, []):
                for syl in rec['syllables']:
                    # 3.0.0: the pronunciation line is 'pron' (respelling by default, or IPA - phonetics.py --pron);
                    # older lyric files have only 'ipa'
                    ipa = syl['pron'] if 'pron' in syl else syl.get('ipa', '')
                    if not ipa or syl.get('ipa_status') in ('pending', 'conflict'):
                        continue
                    tw = pdfmetrics.stringWidth(ipa, F3, isize) * ppp
                    th = isize * 0.95 * ppp
                    x0 = syl['x'] - tw / 2
                    # below every printed text line of this staff (lyrics, romanisation), then step down
                    bands = sorted(rec.get('bands') or [rec['band']])
                    k_ = next((i for i, b in enumerate(bands) if b == rec['band']), 0)
                    has_roman = any(t.get('roman') for t in rec['syllables'])
                    ref = bands[k_ + 1] if has_roman and k_ + 1 < len(bands) else rec['band']   # under the romanisation
                    yb0 = ref[1] + 0.3 * rec['s']
                    hit = None; size_i = isize
                    for size_i in (isize, isize * 0.9, isize * 0.8):      # v2.1: compact first - a little smaller,
                        tw = pdfmetrics.stringWidth(ipa, F3, size_i) * ppp  # a little sideways - before moving away
                        th = size_i * 0.95 * ppp
                        x0 = syl['x'] - tw / 2
                        hit = next((bx for k in range(9) for dx in (0, -0.35 * rec['s'], 0.35 * rec['s'])
                                    for bx in [(x0 + dx, yb0 + k * 0.22 * rec['s'], x0 + dx + tw, yb0 + k * 0.22 * rec['s'] + th)]
                                    if P.free(*bx, thr=0.004, dark=True, padx=0.3 * rec['s'])), None)
                        if hit:     # 3.0 real run: thr 0.012 let IPA sit on a dynamic ('f', 'p') and padx 2 px
                            break   # ran neighbours together ('ænd'ðɛə'); a word gap of 0.3 staff space now
                    if not hit:
                        # v2.2 try-and-error: dense choral pages often have a dynamic or the next staff right under
                        # the lyric line but room between the staff and the lyric: try just above the syllable
                        # (still in this part's zone, directly attached to its syllable, no leader needed)
                        for size_i in (isize * 0.9, isize * 0.8):
                            tw = pdfmetrics.stringWidth(ipa, F3, size_i) * ppp; th = size_i * 0.95 * ppp
                            x0 = syl['x'] - tw / 2
                            # top of the printed syllable's own ink (ascenders and capitals rise above the band)
                            xs0, xs1 = int(syl['x'] - 1.2 * rec['s']), int(syl['x'] + 1.2 * rec['s'])
                            yb_top = int(rec['band'][0] - 0.8 * rec['s'])
                            rows = np.where(P.ink[max(0, yb_top):int(rec['band'][1]), max(0, xs0):xs1].any(1))[0]
                            ink_top = (max(0, yb_top) + rows[0]) if len(rows) else rec['band'][0]
                            yt0 = min(rec['band'][0], ink_top) - 0.3 * rec['s'] - th
                            hit = next((bx for k in range(4) for dx in (0, -0.35 * rec['s'], 0.35 * rec['s'])
                                        for bx in [(x0 + dx, yt0 - k * 0.2 * rec['s'], x0 + dx + tw, yt0 - k * 0.2 * rec['s'] + th)]
                                        if P.free(*bx, thr=0.003, dark=True)), None)
                            if hit:
                                moved.append(dict(page=p, where=f'IPA {syl.get("text")} (above the syllable)',
                                                  x=round(syl['x']), labels=[ipa]))
                                break
                    if not hit:
                        # v2.1: smaller, then the nearest free spot around the syllable with a hairline leader
                        s_ = rec['s']; size_i = max(style['min_size'] * 0.85, isize * 0.8)
                        tw = pdfmetrics.stringWidth(ipa, F3, size_i) * ppp; th = size_i * 0.95 * ppp
                        for bx in iter(lambda: P.nearest(tw, th, syl['x'], yb0, np.arange(-2.4 * s_, 2.41 * s_, 0.3 * s_),
                                                         np.arange(-1.2 * s_, 4.01 * s_, 0.2 * s_), thr=0.004,
                                                         padx=0.3 * s_), None):
                            mid = ((bx[0] + bx[2]) / 2, bx[1] if bx[1] > yb0 else bx[3])
                            if bx[1] < rec['band'][1]:
                                # a leader from under the syllable up through the lyric line crossed the letters
                                # (v2.2 try-and-error); spots above the lyrics are tried without a leader instead
                                P.take(bx); blocked.append(bx)
                                continue
                            if abs(mid[0] - syl['x']) < 0.9 * s_ and abs(bx[1] - yb0) < 1.2 * s_:
                                hit = bx; break
                            if P.clear_path(syl['x'], yb0 - 0.2 * s_, *mid):
                                hit = bx
                                (u0, v0), (u1, v1) = pm(syl['x'], yb0 - 0.2 * s_), pm(*mid)
                                c.saveState(); c.setStrokeColorRGB(*style['ipa_color']); c.setLineWidth(0.25)
                                c.line(u0, v0, u1, v1); c.restoreState()
                                break
                            P.take(bx); blocked.append(bx)       # try the next spot
                        for bx in blocked:
                            P.boxes.remove(bx)
                        blocked.clear()
                        if hit:
                            moved.append(dict(page=p, where=f'IPA {syl.get("text")}', x=round(syl['x']), labels=[ipa],
                                              box=[round(v) for v in hit]))
                    if not hit:
                        # v2.2: last resort before a conflict - a footnote in the page's bottom margin naming the bar
                        # and syllable (placed after all other text of the page; a conflict if even that has no room)
                        mi = None
                        if syl.get('note') and a.score:
                            try:
                                mi = int(str(syl['note']).split('.m')[1].split('.')[0])
                            except (IndexError, ValueError):
                                mi = None
                        bar = (sc['measures'][mi].get('number') or mi + 1) if mi is not None and mi < len(sc['measures']) else '?'
                        margin_ipa.setdefault(p, []).append(dict(bar=bar, part=rec_part_name(rec["sid"]), text=syl.get('text'),
                                                                 ipa=ipa, x=round(syl['x']),
                                                                 resp='pron' in syl and syl.get('pron') != syl.get('ipa')))
                        continue
                    if not hit:
                        conflicts.append(dict(page=p, where=f'IPA {syl.get("text")}', x=round(syl['x']), labels=[ipa]))
                        continue
                    P.take(hit)
                    ipa_bottom[rec['sid']] = max(ipa_bottom.get(rec['sid'], 0), hit[3])
                    draw_text(c, pm, hit[0], hit[3] - 0.2 * th, ipa, F3, size_i)
            tcol = style.get('translation_color', [0.0, 0.45, 0.25])
            tsize0 = style.get('translation_size', 6.4)
            if a.glosses == 'appendix':
                for e in tr_by_page.get(p, []):
                    k_ = int(e.get('k', 0))
                    syl_ = e['rec']['syllables'][k_] if k_ < len(e['rec']['syllables']) else {}
                    deferred.append(dict(page=p, sid=e['sid'], x=round(e['x0']), text=e['text'], bar=_bar_of(syl_),
                                         part=rec_part_name(e['sid'])))
            for e in (tr_by_page.get(p, []) if a.glosses != 'appendix' else []):
                rec, s_ = e['rec'], e['rec']['s']
                avail = (e['xmax'] - e['x0']) / ppp
                size_ = tsize0
                w_ = (pdfmetrics.stringWidth(e['text'], trfont, size_) if trfont else
                      __import__('PIL.ImageFont', fromlist=['x']).truetype(trraster, 64).getlength(e['text']) / 64 * size_)
                if w_ > avail:                          # shrink a little, never below the minimum: then report
                    size_ = max(style['min_size'], tsize0 * avail / w_)
                    w_ = w_ * size_ / tsize0
                th = size_ * 1.0 * ppp
                bands = sorted(rec.get('bands') or [rec['band']])
                y0 = max(b[1] for b in bands if b[0] >= rec['band'][0]) + 0.5 * s_
                if e['sid'] in ipa_bottom:                  # under this staff's IPA line
                    y0 = ipa_bottom[e['sid']] + 0.2 * s_
                boxes = [(e['x0'] + dx, y0 - 0.3 * s_ + k * 0.25 * s_, e['x0'] + dx + w_ * ppp, y0 - 0.3 * s_ + k * 0.25 * s_ + th)
                         for k in range(9) for dx in (0, 0.8 * s_, -0.6 * s_, 1.6 * s_)]
                hit = next((bx for bx in boxes if P.free(*bx, thr=0.012, dark=True)), None)
                lines_ = [e['text']]
                if not hit or w_ > avail + 1:
                    # v2.1: two lines at the minimum size, nearest free spot, hairline leader when it moved away
                    t_ = e['text']; half = (len(t_) + 1) // 2
                    lines_ = [t_] if len(t_) <= 4 else [t_[:half], t_[half:]]
                    size_ = style['min_size']
                    wl = max((pdfmetrics.stringWidth(x, trfont, size_) if trfont else
                              __import__('PIL.ImageFont', fromlist=['x']).truetype(trraster, 64).getlength(x) / 64 * size_)
                             for x in lines_) * ppp
                    th = size_ * 1.05 * ppp * len(lines_)
                    ax = e['x0'] + wl / 2
                    hit = None
                    for bx in iter(lambda: P.nearest(wl, th, ax, y0, np.arange(-3 * s_, 10.01 * s_, 0.4 * s_),
                                                     np.arange(-1.6 * s_, 5.01 * s_, 0.25 * s_)), None):
                        far = abs(bx[1] - y0) > 1.2 * s_ or abs(bx[0] - e['x0']) > 1.5 * s_
                        anc = (min(max(bx[0], e['x0']), e['xmax']), y0 - 0.2 * s_)
                        if not far or P.clear_path(*anc, bx[0], (bx[1] + bx[3]) / 2):
                            hit = bx
                            if far:
                                (u0, v0), (u1, v1) = pm(*anc), pm(bx[0], (bx[1] + bx[3]) / 2)
                                c.saveState(); c.setStrokeColorRGB(*tcol); c.setLineWidth(0.25)
                                c.line(u0, v0, u1, v1); c.restoreState()
                            break
                        P.take(bx); blocked.append(bx)
                    if os.environ.get('CSA_DEBUG') and not hit:
                        import collections as _c
                        why = _c.Counter()
                        for dx in np.arange(-3 * s_, 10.01 * s_, 0.4 * s_):
                            for dy in np.arange(-1.6 * s_, 5.01 * s_, 0.25 * s_):
                                bx = (ax - wl / 2 + dx, y0 + dy, ax + wl / 2 + dx, y0 + dy + th)
                                lab = any(not (bx[2] + 2 < q0 or bx[0] - 2 > q1 or bx[3] + 2 < p0 or bx[1] - 2 > p1) for q0, p0, q1, p1 in P.boxes)
                                ik = P.ink_in(bx[0] - 1, bx[1] - 1, bx[2] + 1, bx[3] + 1, True)
                                why['label' if lab else ('ink' if ik >= 0.012 else 'free')] += 1
                        print('   why', dict(why), 'P.W', P.W, 'P.H', P.H)
                    if os.environ.get('CSA_DEBUG'):
                        print('DEBUG gloss', e['sid'], e['text'], 'tried', len(blocked), 'hit', hit, 'w', round(wl), 'h', round(th), 'y0', round(y0))
                    for bx in blocked:
                        P.boxes.remove(bx)
                    blocked.clear()
                    if hit:
                        moved.append(dict(page=p, where=f'gloss {e["sid"]}', x=round(e['x0']), labels=[e['text']]))
                if not hit and a.glosses == 'fit':
                    # v2.2: a dense choral page has no room under every part's IPA. 3.0 (rc3, P0-07): the phrase
                    # goes to this page's bottom-margin footnote ("譯 m.12 S ..."), and if even that is full, to an
                    # appendix page at the end of THIS file - verbatim, so the review can find every gloss
                    k_ = int(e.get('k', 0))
                    syl_ = e['rec']['syllables'][k_] if k_ < len(e['rec']['syllables']) else {}
                    margin_tr.setdefault(p, []).append(dict(page=p, sid=e['sid'], x=round(e['x0']), text=e['text'],
                                                            bar=_bar_of(syl_), part=rec_part_name(e['sid'])))
                    continue
                if not hit:
                    conflicts.append(dict(page=p, where=f'gloss {e["sid"]}', x=round(e['x0']), labels=[e['text']],
                                          reason='no free space' if not hit else 'too long for the phrase - shorten or '
                                                 'move to the appendix'))
                    continue
                P.take(hit)
                c.setFillColorRGB(*tcol)
                lh_ = (hit[3] - hit[1]) / len(lines_)
                for li, line in enumerate(lines_):
                    yb_ = hit[1] + (li + 1) * lh_ - 0.2 * lh_
                    if trfont:
                        draw_text(c, pm, hit[0], yb_, line, trfont, size_)
                    else:
                        draw_raster(c, pm, hit[0], yb_, line, trraster, size_, tcol)
            if margin_ipa.get(p):
                # one entry per bar and syllable, wrapped into as many lines as the bottom margin holds
                fs = max(style['min_size'], isize * 0.9)
                th = fs * 1.15 * ppp
                ents = [(it, f'm.{it["bar"]} {it["part"]} {it["text"].strip(",.;:")} ({it["ipa"]})') for it in margin_ipa[p]]
                maxw = 0.86 * P.W
                # rc4: the respelling (default since 3.0.0) is not IPA - its footnote says "Pron."
                pfx = 'Pron. ' if any(it.get('resp') for it in margin_ipa[p]) else 'IPA '
                lines_m, cur = [], []
                for it, t_ in ents:
                    trial = ' · '.join([x for _, x in cur] + [t_])
                    if cur and pdfmetrics.stringWidth(pfx + trial, F3, fs) * ppp > maxw:
                        lines_m.append(cur); cur = []
                    cur.append((it, t_))
                if cur:
                    lines_m.append(cur)
                y_ = P.H - 0.015 * P.H
                for ln in reversed(lines_m):
                    txt = pfx + ' · '.join(x for _, x in ln)
                    tw = pdfmetrics.stringWidth(txt, F3, fs) * ppp
                    spot = next((bx for yy in np.arange(y_ - th, P.H * 0.86, -0.25 * th)
                                 for xx in (0.07 * P.W, 0.1 * P.W)
                                 for bx in [(xx, yy, xx + tw, yy + th)] if bx[2] < P.W * 0.97 and P.free(*bx, thr=0.002, dark=True)), None)
                    if spot:
                        P.take(spot); y_ = spot[1]
                        c.setFillColorRGB(*style['ipa_color'])
                        draw_text(c, pm, spot[0], spot[3] - 0.25 * th, txt, F3, fs)
                        for it, _ in ln:
                            moved.append(dict(page=p, where=f'IPA {it["text"]} (page footnote)', x=it['x'], labels=[it['ipa']]))
                    else:
                        for it, _ in ln:
                            conflicts.append(dict(page=p, where=f'IPA {it["text"]}', x=it['x'], labels=[it['ipa']]))
            if margin_tr.get(p):
                fs = style['min_size'] * 1.1
                th = fs * 1.2 * ppp
                maxw = 0.86 * P.W
                lines_m, cur = [], []
                for it in margin_tr[p]:
                    t_ = f'm.{it["bar"]} {it["part"]} {it["text"]}'
                    trial = '  '.join([x for _, x in cur] + [t_])
                    if cur and _trw('譯 ' + trial, fs) * ppp > maxw:
                        lines_m.append(cur); cur = []
                    cur.append((it, t_))
                if cur:
                    lines_m.append(cur)
                y_t = min([b[1] for b in P.boxes if b[1] > P.H * 0.86] + [P.H - 0.015 * P.H])
                tcol_ = style.get('translation_color', [0.0, 0.45, 0.25])
                for ln in reversed(lines_m):
                    txt = '譯 ' + '  '.join(x for _, x in ln)
                    tw = _trw(txt, fs) * ppp
                    spot = next((bx for yy in np.arange(y_t - th, P.H * 0.86, -0.25 * th)
                                 for xx in (0.07 * P.W, 0.1 * P.W)
                                 for bx in [(xx, yy, xx + tw, yy + th)] if bx[2] < P.W * 0.97 and P.free(*bx, thr=0.002, dark=True)), None)
                    if spot:
                        P.take(spot); y_t = spot[1]
                        c.setFillColorRGB(*tcol_)
                        if trfont:
                            draw_text(c, pm, spot[0], spot[3] - 0.25 * th, txt, trfont, fs)
                        else:
                            draw_raster(c, pm, spot[0], spot[3] - 0.25 * th, txt, trraster, fs, tcol_)
                        for it, _ in ln:
                            moved.append(dict(page=p, where=f'gloss {it["sid"]} (page footnote)', x=it['x'], labels=[it['text']]))
                    else:
                        deferred.extend(it for it, _ in ln)
        c.showPage()
    c.save()
    ov_pdf = PdfReader(tmp)
    w = PdfWriter()
    # v2.2: a job over part of a book (job "pages") writes only those pages unless --all-pages; the 48-page
    # collection with one annotated song was 4x larger than needed and hid the work among unannotated pages
    from common import parse_pages
    keep = set(parse_pages(job['pages'], len(reader.pages))) if job.get('pages') and not a.all_pages else None
    for i, page in enumerate(reader.pages):
        if keep is not None and (i + 1) not in keep:
            continue
        page.merge_page(ov_pdf.pages[i])
        w.add_page(page)
    n_appendix = 0
    if deferred:
        n_appendix = _gloss_appendix(w, deferred, trfont, trraster, style, reader.pages[-1])
    w.compress_identical_objects()
    os.remove(tmp)
    # ---- release (3.0): release.Release - plan, gate, staging, readback, index commit, lineage
    import qa, release as REL
    accepted = json.load(open(a.accept)) if a.accept else []
    def _acc(cf):
        return any(x.get('page') == cf['page'] and x.get('where') == cf['where'] and x.get('accepted_by') for x in accepted)
    open_conf = [cf for cf in conflicts if not _acc(cf)]
    if a.allow_conflicts and conflicts and not accepted:
        print('note: --allow-conflicts no longer makes a formal copy; list the conflicts the user accepted in --accept')
    deliv = 'text' if a.no_labels else 'names'
    root = os.path.dirname(job['_path'])
    extra = dict(naming=job['naming'], ties=job['ties'], chord=job.get('chord'), style=job.get('style'),
                 layers=dict(labels=not a.no_labels, ipa=bool(a.lyrics), translation=bool(a.translation)),
                 glosses=a.glosses, all_pages=bool(a.all_pages),
                 accept=qa.file_sha(a.accept) if a.accept else None,
                 cv_notes=(qa.file_sha(a.notes if os.path.isabs(a.notes) else wpath(job, a.notes)) if a.notes else None))
    try:
        R = REL.Release(root, job, deliv if a.score else 'names-cv', [os.path.abspath(a.out)], parts=parts or None,
                        mrange=mr, level=a.release, allow_draft=a.draft or a.allow_conflicts, extra=extra, kind=deliv)
    except REL.ReleaseError as e:
        die(str(e))
    with R:
        reasons = []
        if a.score:
            tr_ = json.load(open(wpath(job, a.translation))) if a.translation else None
            gate = R.preflight(sc, lyrics=lyr if (a.lyrics and deliv == 'text') else None,
                               translation=tr_ if deliv == 'text' else None,
                               text_spec=dict(ipa=bool(a.lyrics), translation=bool(a.translation)) if deliv == 'text' else None,
                               layers=extra['layers'])
        else:
            # 3.0 (rc3, P0-04): the CV route gets the equivalent of the score gate - inventory against the PDF,
            # expected staves from the source, per-staff review at the current notes, binding to the detection
            import cvqa
            npath = a.notes if os.path.isabs(a.notes) else wpath(job, a.notes)
            recs = json.load(open(npath))
            cvb = cvqa.blockers(job, recs, parts or None, root, npath)
            gate = R.preflight(None, layers=extra['layers'], extra_blockers=cvb)
        if open_conf:
            reasons.append(f'E_LAYOUT_CONFLICT: {len(open_conf)} labels/texts not drawn (no free space) and not accepted by the user')
        if missing:
            reasons.append(f'E_NO_POSITION: {len(missing)} notes have no notehead box - not labelled')
        if LBL_STATS.get('unreviewed'):
            reasons.append(f'E_UNREVIEWED_OMITTED: {len(LBL_STATS["unreviewed"])} unreviewed events left unlabelled')
        all_reasons = [f"{b['code']}: {b['message']}" for b in gate['blockers']] + reasons
        final_ok = not all_reasons
        if not final_ok:
            stamp_pdf(w, 'DRAFT - not a checked copy: ' + '; '.join(r.split(':')[0] for r in all_reasons)[:150])
        elif a.release == 'checked':
            stamp_pdf(w, qa.checked_stamp(gate)[:170], color=(0.55, 0.35, 0.0))
        cand = R.candidate(a.out)
        with open(cand, 'wb') as f:
            w.write(f)
        # readback: page count, boxes and rotation of every page unchanged (the engraving is never altered)
        chk = PdfReader(cand)
        src = PdfReader(a.input or job['pdf'])
        src_pages = [pg_ for i_, pg_ in enumerate(src.pages) if keep is None or (i_ + 1) in keep]
        geo_ok = len(chk.pages) == len(src_pages) + n_appendix and all(
            [float(x) for x in p1.cropbox] == [float(x) for x in p2.cropbox] and int(p1.get('/Rotate', 0) or 0) == int(p2.get('/Rotate', 0) or 0)
            for p1, p2 in zip(chk.pages, src_pages))
        if not geo_ok:
            reasons.append('E_PDF_READBACK: page count / boxes / rotation changed')
        R.verified(a.out, geo_ok, dict(pages=len(chk.pages)))
        # 3.0 (rc3, P0-07): read the candidate back and compare it with lists rebuilt from the reviewed data -
        # every name once, right name, near its chord, voice colour, chord order, no collision / ink / small font,
        # every IPA and gloss present (inline, footnote or appendix). Independent of this run's own counters.
        import pdfreview as PRV
        rv_man = dict(source_pages=sorted(keep) if keep is not None else 'all', layers=extra['layers'], parts=parts,
                      measures=a.measures or 'all', naming=job['naming'], ties=job['ties'],
                      only_voice=(ov if (a.score or a.notes) else None), cv_notes=(None if a.score else a.notes))
        prv = PRV.review(job, cand, rv_man, sc if a.score else None, lyr if a.lyrics else None,
                         json.load(open(wpath(job, a.translation))) if a.translation else None)
        if not prv['ok']:
            reasons.append(f'E_PDF_REVIEW: the final-PDF review found {prv["classes"]}')
            for q in prv['problems'][:12]:
                print('  pdf review:', q)
        rep = dict(labels_expected=LBL_STATS.get('expected', 0), labels_placed=placed_n,
                   tie_continuations_not_labelled=LBL_STATS.get('tie_omitted', 0),
                   unpitched_not_labelled=LBL_STATS.get('unpitched_not_labelled', 0), chords_shrunk=shrunk,
                   moved_with_leader=moved, conflicts=conflicts, conflicts_accepted=[cf for cf in conflicts if _acc(cf)],
                   gloss_mode=a.glosses, glosses_in_appendix_only=deferred,
                   notes_without_position=missing[:200], n_without_position=len(missing),
                   unreviewed_events=LBL_STATS.get('unreviewed', [])[:200])
        man = dict(kind='pdf-' + deliv, source_pdf=os.path.relpath(job['pdf'], root),
                   source_sha=json.load(open(wpath(job, 'page_info.json')))['_pdf']['sha'],
                   score=os.path.abspath(a.score) if a.score else None,
                   score_revision=(sc['meta'].get('revision') if a.score else None),
                   parts=parts, measures=a.measures or 'all', naming=job['naming'], ties=job['ties'],
                   source_pages=sorted(keep) if keep is not None else 'all', layers=extra['layers'],
                   layout=dict((k, rep[k]) for k in ('labels_expected', 'labels_placed', 'tie_continuations_not_labelled',
                                                     'n_without_position')) | dict(conflicts=len(conflicts), moved=len(moved),
                                                     gloss_mode=a.glosses, glosses_in_appendix_only=len(deferred),
                                                     appendix_pages=n_appendix),
                   final_review=dict(version=PRV.REVIEW_VERSION, ok=prv['ok'], classes=prv['classes'], stats=prv['stats'],
                                     visual='required: the release stays PENDING_VISUAL_REVIEW (not CURRENT) until '
                                            'pdfreview.py tiles + visual cover every page of this file (rc4)'),
                   only_voice=(ov if (a.score or a.notes) else None),
                   cv_notes=(None if a.score else (os.path.abspath(a.notes) if os.path.isabs(a.notes) else a.notes)))
        res = R.commit(man, reasons)
    status = res['status']
    written = os.path.join(root, res['outputs'][0]['path']) if res['outputs'] else None
    if written and status in ('FINAL', 'CHECKED'):
        rp = PRV.record_path(job, written)
        new_sha = PRV.sha_file(written)
        old = json.load(open(rp)) if os.path.exists(rp) else {}
        rec = dict(pdf_sha=new_sha, programmatic=dict(
            ok=prv['ok'], classes=prv['classes'], stats=prv['stats'], problems=prv['problems'][:300],
            version=PRV.REVIEW_VERSION))
        # a byte-identical PDF keeps the visual review of its pages (3.0 rc3: a re-release after an unrelated
        # data fix wiped the look at 11 unchanged copies); any change to the file needs a new look
        if old.get('pdf_sha') == new_sha and old.get('visual'):
            rec['visual'] = old['visual']
        write_json_atomic(rp, rec, indent=1)
    if a.report:
        write_json_atomic(a.report, dict(rep, output=written, status=status, reasons=all_reasons + [r for r in reasons if r not in all_reasons],
                                         release_gate=gate, release_id=(res['record'] or {}).get('id')), indent=1)
    if written and status in ('FINAL', 'CHECKED') and res.get('record'):
        import release as REL_
        vp = REL_.visual_problems(root, job, res['record'])
        if vp:
            status = f'{status} committed, PENDING_VISUAL_REVIEW (not current until reviewed)'
            print('  next: pdfreview.py tiles job.json ' + os.path.relpath(written, root) + ' ; look at every page ; '
                  'pdfreview.py visual ... --pages ... --reviewer NAME')
    print(f'{status}: {written or a.out + " (not written)"}: {placed_n} labels, {len(conflicts)} layout conflicts, '
          f'{len(missing)} notes without a notehead position')
    for x in res['invalidated']:
        print(f'  outdated earlier release {x[0]} -> {x[3]}')
    for cf in conflicts[:12]:
        print('  conflict', cf['page'], cf['where'], cf['labels'])
    for r in (all_reasons + [r for r in reasons if r not in all_reasons])[:10]:
        print('  reason:', r)
    if res['status'] not in ('FINAL', 'CHECKED'):
        print('NOT FINAL: ' + ('a stamped DRAFT was written' if written else 'nothing written (use --draft for a stamped draft)'))
        sys.exit(EXIT_BLOCKED)


def _gloss_appendix(w, deferred, trfont, trraster, style, like_page):
    """3.0 (rc3): glosses with no room on their page nor in its footnote - one list at the end of the same file,
    verbatim, with page / bar / part, so nothing announced as 'in the appendix' is missing from the delivery"""
    import io
    buf = io.BytesIO()
    W_, H_ = float(like_page.mediabox.width), float(like_page.mediabox.height)
    c = canvas.Canvas(buf, pagesize=(W_, H_))
    fs, y, n = 10, H_ - 60, 1
    col = style.get('translation_color', [0.0, 0.45, 0.25])
    c.setFont('Helvetica-Bold', 11)
    c.drawString(50, H_ - 40, 'Translation glosses not printed on their page (page, bar, part, gloss)')
    for it in deferred:
        txt = f'p.{it["page"]}  m.{it.get("bar", "?")}  {it.get("part", "")}  {it["text"]}'
        if y < 50:
            c.showPage(); n += 1; y = H_ - 50
        c.setFillColorRGB(*col)
        if trfont:
            c.setFont(trfont, fs); c.drawString(50, y, txt)
        else:
            from PIL import Image, ImageDraw, ImageFont
            from reportlab.lib.utils import ImageReader
            f_ = ImageFont.truetype(trraster, 64)
            im = Image.new('RGBA', (int(f_.getlength(txt)) + 8, 84), (255, 255, 255, 0))
            ImageDraw.Draw(im).text((4, 4), txt, font=f_, fill=tuple(int(255 * v) for v in col) + (255,))
            c.drawImage(ImageReader(im), 50, y - 2, width=im.width * fs / 64, height=im.height * fs / 64, mask='auto')
        y -= fs * 1.6
    c.showPage(); c.save()
    for pg in PdfReader(io.BytesIO(buf.getvalue())).pages:
        w.add_page(pg)
    return n


def stamp_pdf(w, text, color=(0.85, 0.0, 0.0)):
    """one line at the top margin of every page (merged as its own layer): red DRAFT, brown CHECKED"""
    import io
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for page in w.pages:
        mb = page.cropbox
        c.setPageSize((float(mb.right), float(mb.top)))
        c.setFillColorRGB(*color)
        c.setFont('Helvetica-Bold', 9 if color == (0.85, 0.0, 0.0) else 7)
        c.drawString(float(mb.left) + 14, float(mb.top) - 14, text)
        c.showPage()
    c.save()
    st = PdfReader(io.BytesIO(buf.getvalue()))
    for page, sp in zip(w.pages, st.pages):
        if int(page.get('/Rotate', 0) or 0) == 0:
            page.merge_page(sp)


def cv_review_state(rec):
    """CV route: apply.py records {"review": {hash, evidence}} per staff when corrections_cv marks it reviewed"""
    rv = rec.get('review')
    if not rv:
        return 'unreviewed'
    if not rv.get('evidence'):
        return 'no-evidence'
    import qa
    return 'reviewed' if rv.get('hash') == qa.cv_hash(rec) else 'stale'


if __name__ == '__main__':
    main()
