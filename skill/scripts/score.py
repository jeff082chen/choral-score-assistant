"""Canonical score model (score.json) - the single source of truth for pitches, rhythm, voices and lyrics.

Every later output (labels, MIDI, MusicXML, lyric alignment) reads score.json; PDF labels and MIDI can never
disagree about a pitch.  Times are exact fractions of a quarter note (strings "3/2"), never accumulated floats.

usage:
  score.py import SCORE.musicxml|.mxl [more pages ...] --out work/score.json [--parts "S,A,T,B,Pno RH,Pno LH"]
           [--omr page.omr ...] [--pages 3,4,...]      import (and concatenate per-page OMR files)
  score.py apply work/score.json corrections.json [--out work/score.json]
  score.py export work/score.json OUT.musicxml [--parts ...]
  score.py show work/score.json [--part B] [--measures 3-5]       event table: part/measure/voice/onset/dur/pitches

model (schema csa-score/2):
  parts:    [{id, name, staves, group, role (voice|accompaniment), midi_program, percussion, perc_key,
             transpose: {chromatic, diatonic, source}}]   (2.3) transposing instruments are stored AS WRITTEN
  measures: [{i, number, time, length, pickup, page, repeat_start, repeat_end, ending, jumps}]   shared timeline
  attrs:    [{part, staff, measure, offset, clef|key|time}]
  tempos:   [{measure, offset, bpm, beat}]           bpm in `beat` units (quarterLength of the referent)
  events:   [{id, part, staff, voice, measure, onset, dur, rest, grace, tuplet, notes:[...], lyrics:[...], status,
             ottava (octaves of an 8va/8vb/15ma line; pitches are stored SOUNDING, the page shows them shifted)}]
  note:     {id, step, alter, octave, printed (alter of the printed accidental | null), tie (start|stop|continue|null),
             locked, unpitched + perc_key (percussion: display position + GM drum key),
             src: {page, bbox:[x,y,w,h] (pixels of work/pages/p-NNN.png), engine, grade}}
"""
import argparse, copy, hashlib, json, os, re, sys
from collections import defaultdict
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))
import music
from common import die, write_json_atomic, EXIT_BLOCKED, wpath

SCHEMA = 'csa-score/2'


def F(x):
    """parse a time value: '3/2', 1.5 (only exact binary floats), Fraction"""
    if isinstance(x, Fr):
        return x
    if isinstance(x, str):
        return Fr(x)
    if isinstance(x, int):
        return Fr(x)
    return Fr(x).limit_denominator(3 * 5 * 7 * 64)


def fs(x):
    x = F(x)
    return str(x.numerator) if x.denominator == 1 else f'{x.numerator}/{x.denominator}'


def meter_len(ts):
    a, b = ts.split('/')
    return Fr(int(a)) * Fr(4, int(b))


# ----------------------------------------------------------------------------- load / save
def load(path):
    if not os.path.exists(path):
        die(f'{path} not found')
    try:
        sc = json.load(open(path, encoding='utf-8'))
    except ValueError as ex:
        die(f'{path}: not valid JSON ({ex})')
    if sc.get('schema') != SCHEMA:
        die(f'{path}: schema {sc.get("schema")!r}, expected {SCHEMA} (re-import, or migrate with score.py import)')
    errs = check_structure(sc)
    if errs:
        die(f'{path}: malformed score ({len(errs)} problems), e.g. ' + '; '.join(errs[:5]))
    return sc


def check_structure(sc):
    """types and references a hand-edited or foreign score.json must satisfy before anything trusts it (v2.2)"""
    errs = []
    for k, t in (('parts', list), ('measures', list), ('attrs', list), ('tempos', list), ('events', list)):
        if not isinstance(sc.get(k), t):
            errs.append(f'"{k}" must be a {t.__name__}')
    if errs:
        return errs
    pids = {p.get('id') for p in sc['parts']}
    nm = len(sc['measures'])
    for i, m in enumerate(sc['measures']):
        try:
            if m.get('i') != i:
                errs.append(f'measure {i}: "i" is {m.get("i")}')
            F(m['length']); meter_len(m['time'])
        except Exception as ex:
            errs.append(f'measure {i}: bad length/time ({ex})')
    for e in sc['events']:
        try:
            if e['part'] not in pids:
                errs.append(f'{e.get("id")}: unknown part {e["part"]}')
            if not 0 <= int(e['measure']) < nm:
                errs.append(f'{e.get("id")}: measure out of range')
            F(e['onset']); F(e['dur'])
            if not isinstance(e['notes'], list) or not isinstance(e.get('voice'), str):
                errs.append(f'{e.get("id")}: notes must be a list and voice a string')
            for n in e['notes']:
                if n['step'] not in music.LETTERS or not isinstance(n['octave'], int) or not isinstance(n['alter'], int):
                    errs.append(f'{n.get("id")}: bad pitch fields')
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as ex:
            errs.append(f'{e.get("id")}: {type(ex).__name__} {ex}')
        if len(errs) > 50:
            break
    return errs


REVIEW_FIELDS = ('review', 'status')


def revision(sc):
    """full revision: every field except meta (review records included)"""
    body = json.dumps({k: v for k, v in sc.items() if k != 'meta'}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def content_revision(sc):
    """what page checks and outputs depend on: music, geometry, scope - NOT review marks or lyrics, so marking a
    bar reviewed does not invalidate the check reports it was based on (v2.2)"""
    def ev(e):
        return {k: v for k, v in e.items() if k not in REVIEW_FIELDS + ('lyrics',)}
    body = {k: v for k, v in sc.items() if k not in ('meta', 'events')}
    body['events'] = [ev(e) for e in sc['events']]
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def save(sc, path):
    """the ONLY way to write a canonical score (atomic, revisions updated). Check scripts must not json.dump it."""
    errs = check_structure(sc)
    if errs:
        raise ValueError('refusing to save a malformed score: ' + '; '.join(errs[:5]))
    m = sc.setdefault('meta', {})
    m['revision'] = revision(sc)
    m['content_revision'] = content_revision(sc)
    m['saved'] = __import__('datetime').datetime.now().isoformat(timespec='seconds')
    write_json_atomic(path, sc)


def measure_starts(sc):
    starts, t = [], Fr(0)
    for m in sc['measures']:
        starts.append(t)
        t += F(m['length'])
    return starts, t


def event_id(part, measure, staff, voice, onset, grace_k=None):
    o = fs(onset).replace('/', '_')
    return f'{part}.m{measure}.s{staff}.v{voice}.o{o}' + (f'.g{grace_k}' if grace_k is not None else '')


def index(sc):
    ev = {e['id']: e for e in sc['events']}
    notes = {n['id']: (e, n) for e in sc['events'] for n in e['notes']}
    return ev, notes


def attr_at(sc, part, staff, measure, offset, kind):
    """clef/key/time in force at (measure, offset) for part/staff."""
    best = None
    for a in sc['attrs']:
        if a['part'] != part or kind not in a:
            continue
        if kind != 'time' and a.get('staff') not in (None, staff):
            continue
        if (a['measure'], F(a['offset'])) <= (measure, F(offset)):
            if best is None or (a['measure'], F(a['offset'])) >= (best['measure'], F(best['offset'])):
                best = a
    return best[kind] if best else ({'clef': 'treble', 'key': 0, 'time': '4/4'}[kind])


# ----------------------------------------------------------------------------- MusicXML import (music21)
def _clef_name(c):
    from music21 import clef as C
    oc = getattr(c, 'octaveChange', 0)
    sign, line = getattr(c, 'sign', 'G'), getattr(c, 'line', 2)
    if sign == 'G':
        return {0: 'treble', -1: 'treble8', 1: 'treble8va'}.get(oc, 'treble')
    if sign == 'F' and line == 4:
        return {0: 'bass', -1: 'bass8'}.get(oc, 'bass')
    if sign == 'F' and line == 3:
        return 'baritone'
    if sign == 'C':
        return {3: 'alto', 4: 'tenor', 1: 'soprano'}.get(line, 'alto')
    return 'treble'


class LayoutError(Exception):
    pass


def parse_layout(spec):
    """"S,A,T,B,Pno:2" -> [("S",1),...,("Pno",2)] - names in score order, ':n' = number of staves"""
    out = []
    for x in [x.strip() for x in spec.split(',') if x.strip()]:
        nme, _, n = x.partition(':')
        out.append((nme.strip(), int(n or 1)))
    return out


def _group_parts(m21parts, layout, strict=False):
    """Group music21 parts/PartStaffs (one staff each) into score parts. With a layout ("Pno:2") the staves are
    assigned in order - robust when an OMR engine splits a grand staff into two parts on some pages."""
    if layout:
        need = sum(n for _, n in layout)
        if need != len(m21parts):
            msg = (f'layout {layout} has {need} staves but the file has {len(m21parts)} '
                f'({", ".join(str(p.partName) for p in m21parts)}): hidden/empty staves on this page? '
                'import that page with its own --parts layout')
            if strict:
                raise LayoutError(msg)
            die(msg)
        groups, k = [], 0
        for name, n in layout:
            groups.append(dict(gid=name, name=name, staves=list(m21parts[k:k + n])))
            k += n
        return groups
    groups = []
    for p in m21parts:
        m = re.match(r'^(.*)-Staff(\d+)$', str(p.id))
        if m and groups and groups[-1]['gid'] == m.group(1):
            groups[-1]['staves'].append(p)
        else:
            groups.append(dict(gid=m.group(1) if m else f'_{len(groups)}', name=p.partName or str(p.id), staves=[p]))
    return groups


OTTAVA_SHIFT = {'8va': 1, '8vb': -1, '15ma': 2, '15mb': -2, '22da': 3, '22db': -3}


def _ottavas(ps):
    """id(element) -> (octaves, spanner_is_transposing) for every note/chord under an 8va/8vb/15ma line of this staff.
    music21 reads MusicXML <octave-shift> as sounding pitches (transposing False); a transposing spanner holds
    written pitches, which the import moves to sounding."""
    from music21 import spanner
    out = {}
    for sp in ps.recurse().getElementsByClass(spanner.Ottava):
        sh = OTTAVA_SHIFT.get(str(sp.type), 0)
        for el in sp.getSpannedElements():
            out[id(el)] = (sh, bool(getattr(sp, 'transposing', False)))
        # a spanner given by its first and last element only: every note between them on this staff
        els = sp.getSpannedElements()
        if len(els) >= 2:
            a, b = els[0], els[-1]
            try:
                oa, ob = a.getOffsetInHierarchy(ps), b.getOffsetInHierarchy(ps)
            except Exception:
                continue
            for el in ps.recurse().notes:
                try:
                    o = el.getOffsetInHierarchy(ps)
                except Exception:
                    continue
                if oa <= o <= ob:
                    out.setdefault(id(el), (sh, bool(getattr(sp, 'transposing', False))))
    return out


def _is_unpitched(el):
    from music21 import note
    if isinstance(el, note.Unpitched):
        return True
    return bool(el.isChord and el.notes and all(isinstance(n, note.Unpitched) for n in el.notes))


def _perc_key(n, ps):
    for src in (getattr(n, 'storedInstrument', None), ps.getInstrument(returnDefault=False)):
        k = getattr(src, 'percMapPitch', None) if src is not None else None
        if k is not None:
            return int(k)
    return None


def _raw_transposes(path):
    """[(chromatic, diatonic) | None per <part> in document order] read from the file's own <transpose> elements (first one per part,
    <octave-change> included). music21's instrument.transposition is not used: it falls back to a class default
    picked from the MIDI program (a part without <transpose> came back as a B-flat clarinet in a test)."""
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                names = [n for n in z.namelist() if n.endswith(('.xml', '.musicxml')) and not n.startswith('META-INF')]
                data = z.read(names[0])
        else:
            data = open(path, 'rb').read()
        root = ET.fromstring(data)
    except Exception:
        return {}
    out = []
    for part in root.iter('part'):
        t = part.find('.//transpose')
        if t is None:
            out.append(None)
            continue
        def num(tag):
            x = t.find(tag)
            return int(float(x.text)) if x is not None and x.text else 0
        oc = num('octave-change')
        out.append((num('chromatic') + 12 * oc, num('diatonic') + 7 * oc))
    return out


def _transpose_by_m21part(m21parts, raw):
    """music21 splits a multi-staff <part> into PartStaffs (ids ...-Staff1, -Staff2): map each back to its
    <part> in document order"""
    out, k = {}, -1
    for ps in m21parts:
        m = re.search(r'-Staff(\d+)$', str(ps.id))
        if not m or m.group(1) == '1' or k < 0:
            k += 1
        out[id(ps)] = raw[k] if 0 <= k < len(raw) else None
    return out


def _instrument_meta(ps, name, transposes=None):
    """part metadata: role and GM program from the MusicXML instrument / the name (program only for accompaniment
    parts - OMR engines write a piano program for every part); transposition ONLY from the file's <transpose>
    (a name never sets it; validate.py reports E_TRANSPOSE_UNSET when the name suggests one)"""
    out = {}
    g = music.instrument_guess(name)
    if g['role'] != 'unknown':
        out['role'] = g['role']
    try:
        ins = ps.getInstrument(returnDefault=False)
    except Exception:
        ins = None
    if ins is not None and ins.midiProgram is not None and g['role'] == 'accompaniment':
        out['midi_program'] = int(ins.midiProgram)
    tr = (transposes or {}).get(id(ps))
    if tr and (tr[0] or tr[1]):
        out['transpose'] = dict(chromatic=tr[0], diatonic=tr[1], source='musicxml')
    return out


def import_musicxml(path, layout=None, page=None, engine='file', measure_base=0, part_ids=None, strict=False):
    from music21 import converter, stream, note, chord, clef, key, meter, tempo, bar, spanner, repeat
    s = converter.parse(path)
    groups = _group_parts(list(s.parts), layout, strict)
    raw_tr = _transpose_by_m21part(list(s.parts), _raw_transposes(path))
    parts, events, attrs, tempos, measures = [], [], [], [], []
    for gi, g in enumerate(groups):
        pid = part_ids[gi] if part_ids else f'P{gi + 1}'
        prec = dict(id=pid, name=g['name'], staves=len(g['staves']), group=None)
        prec.update(_instrument_meta(g['staves'][0], g['name'], raw_tr))
        parts.append(prec)
        for si, ps in enumerate(g['staves']):
            staff = si + 1
            ott = _ottavas(ps)
            mlist = list(ps.getElementsByClass(stream.Measure))
            for mi, m in enumerate(mlist):
                MI = measure_base + mi
                if gi == 0 and si == 0:
                    ts = m.timeSignature or (measures[-1]['time'] if measures else None)
                    tstr = ts if isinstance(ts, str) else (ts.ratioString if ts else '4/4')
                    nominal = meter_len(tstr)
                    actual = F(m.duration.quarterLength)
                    rec = dict(i=MI, number=str(m.number), time=tstr, length=fs(nominal), pickup=False,
                               page=page, repeat_start=False, repeat_end=0, ending=None, jumps=[])
                    if mi == 0 and measure_base == 0 and (m.paddingLeft or 0) > 0:
                        rec['pickup'] = True
                        rec['length'] = fs(actual)
                    lb, rb = m.leftBarline, m.rightBarline
                    if isinstance(lb, bar.Repeat) and lb.direction == 'start':
                        rec['repeat_start'] = True
                    if isinstance(rb, bar.Repeat) and rb.direction == 'end':
                        rec['repeat_end'] = int(rb.times or 2) - 1
                    for rx in m.getElementsByClass(repeat.RepeatExpression):
                        rec['jumps'].append(type(rx).__name__)
                    measures.append(rec)
                for c in m.recurse().getElementsByClass(clef.Clef):
                    attrs.append(dict(part=pid, staff=staff, measure=MI, offset=fs(c.getOffsetInHierarchy(m)),
                                      clef=_clef_name(c)))
                for k in m.recurse().getElementsByClass(key.KeySignature):
                    attrs.append(dict(part=pid, staff=staff, measure=MI, offset=fs(k.getOffsetInHierarchy(m)),
                                      key=int(k.sharps)))
                if staff == 1:
                    for t in m.recurse().getElementsByClass(meter.TimeSignature):
                        attrs.append(dict(part=pid, staff=None, measure=MI, offset=fs(t.getOffsetInHierarchy(m)),
                                          time=t.ratioString))
                if gi == 0 and si == 0:
                    for mm in m.recurse().getElementsByClass(tempo.MetronomeMark):
                        if mm.number:
                            tempos.append(dict(measure=MI, offset=fs(mm.getOffsetInHierarchy(m)), bpm=float(mm.number),
                                               beat=fs(mm.referent.quarterLength)))
                gcount = {}
                for el in m.recurse().notesAndRests:
                    v = el.activeSite
                    voice = str(v.id) if isinstance(v, stream.Voice) else '1'
                    voice = re.sub(r'\D', '', voice) or '1'
                    on = F(el.getOffsetInHierarchy(m))
                    grace = bool(el.duration.isGrace)
                    gk = None
                    if grace:
                        gk = gcount.get((voice, on), 0)
                        gcount[(voice, on)] = gk + 1
                    eid = event_id(pid, MI, staff, voice, on, gk)
                    tup = None
                    if el.duration.tuplets:          # v2.2: every (nested) ratio, outer first
                        tup = ','.join(f'{t.numberNotesActual}:{t.numberNotesNormal}' for t in el.duration.tuplets)
                    ev = dict(id=eid, part=pid, staff=staff, voice=voice, measure=MI, onset=fs(on),
                              dur=fs(0 if grace else el.duration.quarterLength), rest=bool(el.isRest), grace=grace,
                              tuplet=tup, notes=[], lyrics=[], status='auto', src_engine=engine)
                    if grace:
                        ev['grace_slash'] = bool(getattr(el.duration, 'slash', False))
                    # printed value as the source wrote it (a reduced fraction cannot tell 2/3 = triplet quarter
                    # from other notations) and source-hidden rests (MusicXML <forward>, print-object="no")
                    if el.duration.type not in (None, 'zero', 'complex', 'inexpressible'):
                        ev['type'], ev['dots'] = el.duration.type, int(el.duration.dots or 0)
                    if el.isRest and getattr(el.style, 'hideObjectOnPrint', False):
                        ev['hidden'] = True
                    if not el.isRest and _is_unpitched(el):
                        # 2.3: unpitched percussion - the display position is kept for the page checks, the GM drum
                        # key for playback; no pitch names are drawn for these notes
                        ns = list(el.notes) if el.isChord else [el]
                        for k, n in enumerate(ns):
                            ev['notes'].append(dict(id=f'{eid}.n{k}', step=n.displayStep, alter=0, octave=int(n.displayOctave),
                                                    printed=None, tie=(n.tie.type if n.tie else None), locked=False,
                                                    unpitched=True, perc_key=_perc_key(n, ps),
                                                    src=dict(page=page, engine=engine)))
                        prec['percussion'] = True
                        prec.setdefault('role', 'accompaniment')
                    elif not el.isRest:
                        shift = ott.get(id(el), (0, False))
                        if shift[0]:
                            ev['ottava'] = shift[0]          # pitches are stored SOUNDING; the page shows them 8ve(s) off
                        ns = list(el.notes) if el.isChord else [el]
                        ns.sort(key=lambda n: n.pitch.ps)
                        for k, n in enumerate(ns):
                            p = n.pitch
                            acc = p.accidental
                            printed = None
                            if acc is not None and acc.displayStatus:
                                printed = int(acc.alter)
                            oc_ = int(p.octave) + (shift[0] if shift[1] else 0)   # written under a transposing 8va spanner
                            ev['notes'].append(dict(id=f'{eid}.n{k}', step=p.step, alter=int(p.alter), octave=oc_,
                                                    printed=printed, tie=(n.tie.type if n.tie else None), locked=False,
                                                    src=dict(page=page, engine=engine)))
                    for ly in getattr(el, 'lyrics', []) or []:
                        if ly.text:
                            ev['lyrics'].append(dict(verse=int(ly.number or 1), text=ly.text,
                                                     syllabic=ly.syllabic or 'single'))
                    if ev['id'] in {e['id'] for e in events[-40:]}:
                        ev['id'] += '.dup'
                        for k, n in enumerate(ev['notes']):
                            n['id'] = f'{ev["id"]}.n{k}'
                    events.append(ev)
    _raw_grace_slash(path, events, measure_base)
    sc = dict(schema=SCHEMA, meta=dict(sources=[dict(file=os.path.abspath(path), engine=engine, page=page)]),
              parts=parts, measures=measures, attrs=attrs, tempos=tempos, events=events)
    return sc


def _raw_grace_slash(path, events, measure_base=0):
    """v3.0 (rc3): music21 reads <grace/> without slash="yes" as slashed (its default); MusicXML's default is
    no slash. The slash is taken from the file itself, matched by bar, onset, pitches and order."""
    try:
        import mxlcheck
        raw = mxlcheck.read_xml(path)
    except Exception:
        return
    look = defaultdict(set)
    for p in raw:
        for e in p['events']:
            if e['grace']:
                look[(e['measure'] + measure_base, e['onset'], tuple(sorted(n[:3] for n in e['notes'])), e['gk'])].add(e['slash'])
    for e in events:
        if e.get('grace'):
            m_ = re.search(r'\.g(\d+)', e['id'])
            k = (e['measure'], F(e['onset']), tuple(sorted((n['step'], n['alter'], n['octave']) for n in e['notes'])),
                 int(m_.group(1)) if m_ else 0)
            v = look.get(k)
            if v and len(v) == 1:
                e['grace_slash'] = v.pop()


def concat(scores, all_parts=None):
    """Concatenate per-page imports into one score. Parts are matched by id; a page may lack some parts (a
    staff the engine did not recognise) when `all_parts` gives the full list - the caller records those part
    gaps in score['scope'] (v2.2)."""
    base = copy.deepcopy(scores[0])
    if all_parts:
        have = {p['id'] for p in base['parts']}
        base['parts'] = [dict(p) for p in all_parts]
    for sc in scores[1:]:
        ids = {p['id']: p['staves'] for p in base['parts']}
        if all_parts:
            bad = [p for p in sc['parts'] if ids.get(p['id']) != p['staves']]
        else:
            bad = [] if [p['staves'] for p in sc['parts']] == [p['staves'] for p in base['parts']] else sc['parts']
        if bad:
            die('page imports have different part/staff layouts: map them explicitly (hidden staves?) '
                f'{[p["staves"] for p in base["parts"]]} vs {[p["staves"] for p in sc["parts"]]}')
        base['measures'] += sc['measures']
        base['attrs'] += sc['attrs']
        base['tempos'] += sc['tempos']
        base['events'] += sc['events']
        base['meta']['sources'] += sc['meta']['sources']
    # carry key/time forward: per-page OMR repeats headers; drop attrs identical to the one in force
    keep = []
    for a in sorted(base['attrs'], key=lambda a: (a['part'], a.get('staff') or 0, a['measure'], F(a['offset']))):
        kind = next(k for k in ('clef', 'key', 'time') if k in a)
        prev = [b for b in keep if b['part'] == a['part'] and kind in b and (kind == 'time' or b.get('staff') == a.get('staff'))]
        if prev and prev[-1][kind] == a[kind]:
            continue
        keep.append(a)
    base['attrs'] = keep
    start = base['measures'][0]['i'] if base['measures'] else 0
    for k, m in enumerate(base['measures']):
        m['i'] = start + k
    return base


# ----------------------------------------------------------------------------- respelling (accidental state machine)
def respell(sc, scope='octave', only_measures=None, report=None):
    """Re-derive `alter` of every non-locked note from key signature + printed accidentals + ties.
    Returns the list of notes whose alter changed (id, old, new)."""
    changed = []
    by_staff = {}
    for e in sc['events']:
        if e['rest'] or all(n.get('unpitched') for n in e['notes']):      # percussion: no pitch to spell
            continue
        by_staff.setdefault((e['part'], e['staff']), []).append(e)
    for (pid, staff), evs in by_staff.items():
        evs.sort(key=lambda e: (e['measure'], F(e['onset'])))
        items, refs = [], []
        tie_open = {}                     # (step, octave) -> alter of an open tie start in this part/staff
        for e in evs:
            for n in e['notes']:
                tf = None
                if n.get('tie') in ('stop', 'continue'):
                    tf = tie_open.get((n['step'], n['octave']))
                items.append(dict(measure=e['measure'], onset=F(e['onset']), step=n['step'], octave=n['octave'],
                                  printed=n.get('printed'), tie_from=tf, event=e['id'],
                                  grace=(int((re.search(r'\.g(\d+)$', e['id']) or [0, 0])[1]) + 1 if e.get('grace') else 0)))
                refs.append((e, n))
                if n.get('tie') in ('start', 'continue'):
                    tie_open[(n['step'], n['octave'])] = n['alter'] if n.get('locked') else None
        res = music.spell(items, lambda it: attr_at(sc, pid, staff, it['measure'], it['onset'], 'key'), scope)
        # second pass so tie_from uses the respelled value of the start note
        tie_open = {}
        for k, ((e, n), (alt, why)) in enumerate(zip(refs, res)):
            if n.get('tie') in ('stop', 'continue') and n.get('printed') is None:
                t = tie_open.get((n['step'], n['octave']))
                if t is not None:
                    alt, why = t, 'tie'
            if n.get('locked'):
                alt = n['alter']
            if n.get('tie') in ('start', 'continue'):
                tie_open[(n['step'], n['octave'])] = alt
            if only_measures is not None and e['measure'] not in only_measures:
                continue
            if alt != n['alter']:
                changed.append((n['id'], n['alter'], alt, why))
                n['alter'] = alt
    return changed


def check_spelling(sc, scope='octave'):
    """Diagnostics only: where does the stored alter disagree with the accidental rules?"""
    tmp = copy.deepcopy(sc)
    return respell(tmp, scope)


# ----------------------------------------------------------------------------- corrections
def _measures(spec):
    """[0, 1, "4-7"] -> [0, 1, 4, 5, 6, 7]"""
    out = []
    for x in spec:
        if isinstance(x, str) and '-' in x:
            a, b = x.split('-')
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(x))
    return out


def apply_ops(sc, ops, scope='octave', job_root=None, reviewer=None):
    """Apply correction operations as ONE transaction: all succeed or the score is unchanged (v2.1 left a
    partly modified score in memory). Unknown ids are errors (never silently skipped).
    Returns (errors, touched_measures)."""
    work = copy.deepcopy(sc)
    errors, touched = _apply_ops_inplace(work, ops, scope, job_root, reviewer)
    if not errors:
        sc.clear()
        sc.update(work)
    return errors, touched


def _apply_ops_inplace(sc, ops, scope='octave', job_root=None, reviewer=None):
    """see apply_ops"""
    errors, touched = [], set()
    pend_marks, pend_playback = [], []
    base_content_rev = content_revision(sc)       # what the cited evidence images must show
    if isinstance(ops, dict):
        if ops.get('base_revision') and ops['base_revision'] != sc.get('meta', {}).get('revision'):
            errors.append(f'corrections were written for revision {ops["base_revision"]}, score is '
                          f'{sc.get("meta", {}).get("revision")}: re-check every op (ids may have moved)')
        ops = ops.get('ops', [])
    for k, op in enumerate(ops):
        ev, notes = index(sc)
        kind = op.get('op')
        try:
            if kind in ('set_pitch', 'set_printed', 'del_note', 'tie', 'untie'):
                nid = op.get('note') or op.get('from')
                if nid not in notes:
                    raise KeyError(f'note {nid} not found')
                e, n = notes[nid]
                touched.update({e['measure'], e['measure'] + 1})
                if kind == 'set_pitch':
                    st, al, oc = music.parse_pitch(op['pitch'])
                    n.update(step=st, alter=al, octave=oc, locked=True)
                    if 'printed' in op:
                        n['printed'] = None if op['printed'] is None else music.PRINTED[op['printed']]
                elif kind == 'set_printed':
                    p = op['printed']
                    n['printed'] = None if p is None else music.PRINTED[p]
                    n['locked'] = False
                elif kind == 'del_note':
                    e['notes'].remove(n)
                    if not e['notes']:
                        sc['events'].remove(e)
                elif kind == 'tie':
                    if op['to'] not in notes:
                        raise KeyError(f'note {op["to"]} not found')
                    e2, n2 = notes[op['to']]
                    starts, _ = measure_starts(sc)
                    end1 = starts[e['measure']] + F(e['onset']) + F(e['dur'])
                    on2 = starts[e2['measure']] + F(e2['onset'])
                    if (n['step'], n['octave']) != (n2['step'], n2['octave']):
                        raise ValueError(f'tie {nid} -> {op["to"]}: different staff positions (that is a slur)')
                    if end1 != on2:
                        raise ValueError(f'tie {nid} -> {op["to"]}: second note does not start where the first ends')
                    n['tie'] = 'continue' if n.get('tie') in ('stop', 'continue') else 'start'
                    n2['tie'] = 'continue' if n2.get('tie') in ('start', 'continue') else 'stop'
                    touched.update({e2['measure'], e2['measure'] + 1})
                elif kind == 'untie':
                    # outgoing tie removed: start -> none, continue -> stop; on a stop note the incoming tie goes
                    # (v2.1 left a lone 'stop' in place, which the validator then reported as dangling)
                    n['tie'] = {'start': None, 'continue': 'stop', 'stop': None}.get(n.get('tie'), n.get('tie'))
                    if op.get('to'):
                        e2, n2 = notes[op['to']]
                        n2['tie'] = {'stop': None, 'continue': 'start'}.get(n2.get('tie'), n2.get('tie'))
            elif kind in ('set_dur', 'set_voice', 'del_event', 'add_note', 'set_onset', 'set_rest', 'set_type'):
                if op['event'] not in ev:
                    raise KeyError(f'event {op["event"]} not found')
                e = ev[op['event']]
                touched.add(e['measure'])
                if kind == 'set_dur':
                    e['dur'] = fs(F(op['dur']))
                    e['tuplet'] = op.get('tuplet', e.get('tuplet'))
                    # the printed value read with the old duration no longer applies (v2.2: a stale 'half' made
                    # the checks expect an open head on a corrected double-dotted quarter)
                    e.pop('type', None); e.pop('dots', None)
                    if op.get('type'):
                        e['type'], e['dots'] = op['type'], int(op.get('dots', 0))
                    if 'slash' in op:        # v3.0 (rc3): a grace note's slash (acciaccatura) - exported to MusicXML
                        if not e.get('grace'):
                            raise ValueError(f'slash on {e["id"]}: only a grace note has a slash')
                        e['grace_slash'] = bool(op['slash'])
                elif kind == 'set_type':
                    # printed note value (MusicXML <type>/<dot>); null clears it so it is derived from dur again
                    e.pop('type', None); e.pop('dots', None)
                    if op.get('type'):
                        e['type'], e['dots'] = op['type'], int(op.get('dots', 0))
                    if 'slash' in op:        # v3.0 (rc3): a grace note's slash (acciaccatura) - exported to MusicXML
                        if not e.get('grace'):
                            raise ValueError(f'slash on {e["id"]}: only a grace note has a slash')
                        e['grace_slash'] = bool(op['slash'])
                elif kind == 'set_onset':
                    e['onset'] = fs(F(op['onset']))
                elif kind == 'set_voice':
                    e['voice'] = str(op['voice'])
                elif kind == 'del_event':
                    sc['events'].remove(e)
                elif kind == 'set_rest':
                    e['rest'], e['notes'] = True, []
                elif kind == 'add_note':
                    st, al, oc = music.parse_pitch(op['pitch'])
                    k2 = 1 + max([int(n['id'].rsplit('.n', 1)[1]) for n in e['notes']] or [-1])
                    e['notes'].append(dict(id=f'{e["id"]}.n{k2}', step=st, alter=al, octave=oc, locked=True,
                                           printed=None if op.get('printed') is None else music.PRINTED[op['printed']],
                                           tie=None, src=dict(engine='manual')))
                    e['rest'] = False
                    e['notes'].sort(key=lambda n: music.midi_number(n['step'], n['octave'], n['alter']))
            elif kind == 'add_event':
                mi = int(op['measure'])
                gk = None
                if op.get('grace'):         # grace notes: duration 0 at the onset of the note they precede, in order
                    gk = sum(1 for x in sc['events'] if x.get('grace') and x['part'] == op['part'] and x['measure'] == mi
                             and x['voice'] == str(op.get('voice', '1')) and F(x['onset']) == F(op['onset']))
                eid = event_id(op['part'], mi, int(op.get('staff', 1)), str(op.get('voice', '1')), F(op['onset']), gk)
                k_ = 1
                base_id = eid
                while eid in ev:                       # ids are stable names, not positions: a moved event keeps
                    eid = f'{base_id}.a{k_}'            # its id, so a new event at that onset gets a suffix
                    k_ += 1
                e = dict(id=eid, part=op['part'], staff=int(op.get('staff', 1)), voice=str(op.get('voice', '1')),
                         measure=mi, onset=fs(F(op['onset'])), dur='0' if op.get('grace') else fs(F(op['dur'])),
                         rest=not op.get('pitches'), grace=bool(op.get('grace')), tuplet=op.get('tuplet'), notes=[],
                         lyrics=[], status='manual')
                if op.get('type'):
                    e['type'], e['dots'] = op['type'], int(op.get('dots', 0))
                if op.get('slash'):
                    e['grace_slash'] = True
                prs = op.get('printed') or [None] * len(op.get('pitches', []))
                for j, p in enumerate(op.get('pitches', [])):
                    st, al, oc = music.parse_pitch(p)
                    e['notes'].append(dict(id=f'{eid}.n{j}', step=st, alter=al, octave=oc,
                                           printed=None if prs[j] is None else music.PRINTED[prs[j]], tie=None,
                                           locked=True, src=dict(engine='manual')))
                sc['events'].append(e)
                touched.add(mi)
            elif kind == 'set_clef':
                # OMR read a staff under the wrong clef (typical: tenor treble8 read as treble): move every
                # note from that point on to the pitch its staff POSITION has under the right clef
                pid, staff, m0 = op['part'], int(op.get('staff', 1)), int(op.get('measure', 0))
                m1 = int(op.get('to_measure', 10 ** 9))
                old = op.get('old')
                for e in sc['events']:
                    if e['part'] == pid and e['staff'] == staff and m0 <= e['measure'] <= m1:
                        oc_ = old or attr_at(sc, pid, staff, e['measure'], e['onset'], 'clef')
                        for n in e['notes']:
                            pos = music.staff_pos(oc_, n['step'], n['octave'])
                            n['step'], n['octave'] = music.diatonic(op['clef'], pos)
                        touched.add(e['measure'])
                after = None
                if m1 < len(sc['measures']) - 1:       # v2.2: a bounded fix restores the clef that follows it
                    nxt = [a for a in sc['attrs'] if a['part'] == pid and a.get('staff') == staff and 'clef' in a
                           and a['measure'] == m1 + 1 and F(a['offset']) == 0]
                    if not nxt:
                        after = attr_at(sc, pid, staff, m1 + 1, '0', 'clef')
                sc['attrs'] = [a for a in sc['attrs'] if not (a['part'] == pid and a.get('staff') == staff and 'clef' in a
                                                               and m0 <= a['measure'] <= m1)]
                sc['attrs'].append(dict(part=pid, staff=staff, measure=m0, offset='0', clef=op['clef']))
                if after is not None:
                    sc['attrs'].append(dict(part=pid, staff=staff, measure=m1 + 1, offset='0', clef=after))
                touched.update(range(m0, min(m1, len(sc['measures']) - 1) + 2))
            elif kind == 'set_key':
                pids = [op['part']] if op.get('part') else [p['id'] for p in sc['parts']]
                for pid in pids:
                    for staff in range(1, 1 + next(p['staves'] for p in sc['parts'] if p['id'] == pid)):
                        sc['attrs'] = [a for a in sc['attrs'] if not (a['part'] == pid and a.get('staff') == staff
                                                                       and 'key' in a and a['measure'] == int(op['measure']))]
                        sc['attrs'].append(dict(part=pid, staff=staff, measure=int(op['measure']),
                                                offset=op.get('offset', '0'), key=int(op['key'])))
                touched.update(range(int(op['measure']), len(sc['measures'])))
            elif kind == 'set_time':
                # meter change the reading missed: bar lengths, the time attrs of every part, and the meter that
                # follows the changed range is restored (v2.2)
                m0 = int(op['measure']); m1 = int(op.get('to_measure', m0))
                after = sc['measures'][m1 + 1]['time'] if m1 + 1 < len(sc['measures']) else None
                for mi in range(m0, m1 + 1):
                    sc['measures'][mi]['time'] = op['time']
                    if not sc['measures'][mi].get('pickup'):
                        sc['measures'][mi]['length'] = fs(meter_len(op['time']))
                    touched.add(mi)
                for p in sc['parts']:
                    sc['attrs'] = [a for a in sc['attrs'] if not (a['part'] == p['id'] and 'time' in a and m0 <= a['measure'] <= m1 + 1)]
                    sc['attrs'].append(dict(part=p['id'], staff=None, measure=m0, offset='0', time=op['time']))
                    if after:
                        sc['attrs'].append(dict(part=p['id'], staff=None, measure=m1 + 1, offset='0', time=after))
            elif kind == 'set_measure':
                m = sc['measures'][int(op['measure'])]
                for kk in ('pickup', 'length', 'time', 'repeat_start', 'repeat_end', 'ending', 'jumps'):
                    if kk in op:
                        m[kk] = fs(F(op[kk])) if kk == 'length' else op[kk]
            elif kind == 'set_tempo':
                sc['tempos'] = [t for t in sc['tempos'] if not (t['measure'] == int(op['measure']) and
                                                                 F(t['offset']) == F(op.get('offset', '0')))]
                sc['tempos'].append(dict(measure=int(op['measure']), offset=fs(F(op.get('offset', '0'))),
                                         bpm=float(op['bpm']), beat=fs(F(op.get('beat', '1')))))
            elif kind == 'set_part':
                p = next(p for p in sc['parts'] if p['id'] == op['part'])
                for kk in ('name', 'group', 'range'):
                    if kk in op:
                        p[kk] = op[kk]
            elif kind == 'set_lyric':
                e = ev[op['event']]
                e['lyrics'] = [l for l in e['lyrics'] if l['verse'] != int(op.get('verse', 1))]
                if op.get('text'):
                    e['lyrics'].append(dict(verse=int(op.get('verse', 1)), text=op['text'],
                                            syllabic=op.get('syllabic', 'single')))
            elif kind == 'mark':
                # v2.2: a review record is bound to the event content it was compared against and carries
                # evidence (the sweep / zoom / re-engraving image looked at, or an independent source)
                import qa
                sel = set(_measures(op.get('measures', [])))
                aspects = op.get('aspects') or ['pitch', 'rhythm']
                if op.get('status', 'reviewed') != 'reviewed':
                    raise ValueError('mark: status must be "reviewed" (use "unmark" to withdraw)')
                parts_ = [op['part']] if op.get('part') else None
                if parts_:
                    known = {p['id'] for p in sc['parts']} | {p['name'] for p in sc['parts']}
                    if op['part'] not in known:
                        raise KeyError(f'part {op["part"]} not found')
                    parts_ = [p['id'] for p in sc['parts'] if op['part'] in (p['id'], p['name'])]
                ok, why = qa.evidence_ok(job_root, op.get('evidence'), sorted(sel), parts_, base_content_rev)
                if not ok:
                    raise ValueError(f'mark: {why}')
                hit = 0
                for e in sc['events']:
                    if e['measure'] in sel and (not parts_ or e['part'] in parts_) and \
                            (not op.get('staff') or e['staff'] == int(op['staff'])) and \
                            (not op.get('voice') or e['voice'] == str(op['voice'])):
                        pend_marks.append((e, aspects, op['evidence'], op.get('reviewer') or reviewer or 'unknown'))
                        hit += 1
                if not hit:
                    raise ValueError(f'mark: no event in measures {sorted(sel)[:8]} for part {op.get("part")}')
            elif kind == 'unmark':
                sel = set(_measures(op.get('measures', [])))
                for e in sc['events']:
                    if e['measure'] in sel and (not op.get('part') or e['part'] == op['part']):
                        e.pop('review', None); e['status'] = 'auto'
            elif kind == 'accept_gap':
                # an explicitly judged gap in one voice: implied rest (engraving omitted it) - with a reason
                for k_ in ('part', 'staff', 'voice', 'measure', 'from', 'to', 'kind', 'reason'):
                    if k_ not in op:
                        raise ValueError(f'accept_gap needs {k_}')
                if op['kind'] not in ('implied_rest', 'voice_absent'):
                    raise ValueError('accept_gap kind: implied_rest | voice_absent')
                sc.setdefault('accepted_gaps', []).append(dict(part=op['part'], staff=int(op['staff']), voice=str(op['voice']),
                                                               measure=int(op['measure']), start=fs(F(op['from'])),
                                                               end=fs(F(op['to'])), kind=op['kind'], reason=op['reason'],
                                                               reviewer=op.get('reviewer') or reviewer))
            elif kind == 'resolve_scope_gap':
                # a page/part gap filled by hand (or deliberately left out): which gap, how, on what evidence
                import qa
                ok, why = qa.evidence_ok(job_root, op.get('evidence'))
                if not ok or not op.get('reason'):
                    raise ValueError(f'resolve_scope_gap needs evidence and a reason ({why})')
                hit = 0
                for g in sc.get('scope', {}).get('part_gaps', []) + sc.get('scope', {}).get('gaps', []):
                    if g.get('page') == op.get('page') and (not op.get('part') or g.get('part') == op['part']) and \
                            (op.get('system') is None or g.get('system') == op['system']):
                        g['state'] = op.get('state', 'filled')
                        g['resolution'] = dict(reason=op['reason'], evidence=op['evidence'],
                                               reviewer=op.get('reviewer') or reviewer, at=qa.now())
                        hit += 1
                if not hit:
                    raise ValueError(f'no scope gap on page {op.get("page")} part {op.get("part")}')
            elif kind == 'set_lv':
                # logical voice identity (B1/B2, piano RH inner voice ...), independent of OMR voice numbers
                sel = set(_measures(op.get('measures', [])))
                n_ = 0
                for e in sc['events']:
                    if e['part'] == op['part'] and (not sel or e['measure'] in sel) and \
                            (not op.get('staff') or e['staff'] == int(op['staff'])) and \
                            (not op.get('voice') or e['voice'] == str(op['voice'])) and \
                            (not op.get('events') or e['id'] in op['events']):
                        e['lv'] = op['lv']; n_ += 1; touched.add(e['measure'])
                if not n_:
                    raise ValueError('set_lv matched no event')
            elif kind == 'set_ottava':
                # 2.3: an 8va / 8vb / 15ma line the reading missed (or invented). Stored pitches are SOUNDING, so the
                # notes under the line move by (new - old) octaves; e['ottava'] tells the page checks and the box
                # linking where the heads are printed. Range: from (measure, onset) to (to_measure, to_onset) incl.
                pid, staff = op['part'], int(op.get('staff', 1))
                sh = int(op['shift'])
                if sh not in (-3, -2, -1, 0, 1, 2, 3):
                    raise ValueError('shift: octaves, -3..3 (8va = 1, 8vb = -1, 15ma = 2, 0 = no line)')
                a_ = (int(op['measure']), F(op.get('onset', '0')))
                b_ = (int(op.get('to_measure', op['measure'])), F(op.get('to_onset', '1000')))
                n_ = 0
                for e in sc['events']:
                    if e['part'] == pid and e['staff'] == staff and not e['rest'] and \
                            a_ <= (e['measure'], F(e['onset'])) <= b_:
                        d_ = sh - int(e.get('ottava', 0) or 0)
                        for n in e['notes']:
                            if not n.get('unpitched'):
                                n['octave'] += d_
                        if sh:
                            e['ottava'] = sh
                        else:
                            e.pop('ottava', None)
                        touched.add(e['measure']); n_ += 1
                if not n_:
                    raise ValueError('set_ottava matched no note')
            elif kind == 'set_transpose':
                # 2.3: written -> sounding interval of a transposing instrument ({"chromatic": -2, "diatonic": -1} for
                # B-flat clarinet; 0/0 = confirmed concert pitch). Stored pitches stay as written.
                part = next(p_ for p_ in sc['parts'] if op['part'] in (p_['id'], p_['name']))
                part['transpose'] = dict(chromatic=int(op['chromatic']), diatonic=int(op.get('diatonic', 0)),
                                         source=op.get('source', 'user'))
            elif kind == 'set_part':
                # 2.3: role (voice | accompaniment), GM program, default percussion key of a part
                part = next(p_ for p_ in sc['parts'] if op['part'] in (p_['id'], p_['name']))
                for k_ in ('role', 'midi_program', 'perc_key', 'percussion'):
                    if k_ in op:
                        if k_ == 'role' and op[k_] not in ('voice', 'accompaniment'):
                            raise ValueError('role: voice | accompaniment')
                        part[k_] = op[k_]
            elif kind == 'set_unpitched':
                # 2.3: notes of a percussion staff read as pitched (or the reverse); key = GM drum key
                n_ = 0
                for e in sc['events']:
                    for n in e['notes']:
                        if n['id'] in op.get('notes', []) or e['id'] in op.get('events', []) or \
                                (op.get('part') and e['part'] == op['part'] and (not op.get('staff') or e['staff'] == int(op['staff']))):
                            if op.get('unpitched', True):
                                n['unpitched'] = True
                                if op.get('key') is not None:
                                    n['perc_key'] = int(op['key'])
                            else:
                                n.pop('unpitched', None); n.pop('perc_key', None)
                            n_ += 1; touched.add(e['measure'])
                if not n_:
                    raise ValueError('set_unpitched matched no note')
            elif kind == 'confirm_playback':
                # 3.0: transposition / drum keys of a part confirmed from the print (instrument name, "in Bb",
                # percussion legend) - hashed at the END of the batch, so a set_transpose in the same batch counts
                import qa
                pid = next((p['id'] for p in sc['parts'] if op['part'] in (p['id'], p['name'])), None)
                if pid is None:
                    raise KeyError(f'part {op["part"]} not found')
                ok, why = qa.evidence_ok(job_root, op.get('evidence'))
                if not ok:
                    raise ValueError(f'confirm_playback: {why}')
                pend_playback.append((pid, op['evidence'], op.get('reviewer') or reviewer or 'unknown'))
            elif kind == 'set_source':
                # 3.0: the kind of source the notes came from (pdf | photo | musicxml | manual) - decides which page
                # checks the release gate requires
                import qa
                if op.get('kind') not in qa.SOURCE_KINDS:
                    raise ValueError(f'set_source kind: one of {sorted(qa.SOURCE_KINDS)}')
                if not op.get('reason'):
                    raise ValueError('set_source needs a reason')
                sc.setdefault('meta', {})['source_kind'] = op['kind']
                sc['meta'].setdefault('source_history', []).append(dict(kind=op['kind'], reason=op['reason'],
                                                                        reviewer=op.get('reviewer') or reviewer))
            else:
                raise ValueError(f'unknown op {kind!r}')
        except (KeyError, ValueError, StopIteration) as ex:
            errors.append(f'op #{k} {kind}: {ex}')
    if touched:
        respell(sc, scope, only_measures=touched)
    if not errors:                       # marks hash the FINAL content of this batch
        import qa
        for e, aspects, evd, who in pend_marks:
            if any(e is x for x in sc['events']):
                record_e = e
                qa.record_review(sc, record_e, aspects, evd, who)
        for pid, evd, who in pend_playback:
            p = next(p for p in sc['parts'] if p['id'] == pid)
            p['playback_review'] = dict(hash=qa.playback_hash(sc, pid), evidence=evd,
                                        reviewer=who, at=qa.now())
    return errors, touched


# ----------------------------------------------------------------------------- export (music21)
def to_music21(sc, parts=None):
    from music21 import stream, note, chord, clef, key, meter, tempo, duration, tie, pitch, articulations, bar
    from music21 import metadata
    CL = {'treble': clef.TrebleClef, 'treble8': clef.Treble8vbClef, 'treble8va': clef.Treble8vaClef,
          'bass': clef.BassClef, 'bass8': clef.Bass8vbClef, 'alto': clef.AltoClef, 'tenor': clef.TenorClef,
          'soprano': clef.SopranoClef, 'baritone': clef.CBaritoneClef}
    s = stream.Score()
    s.metadata = metadata.Metadata(title=sc.get('meta', {}).get('title', ''))
    for p in sc['parts']:
        if parts and p['id'] not in parts and p['name'] not in parts:
            continue
        group = []
        for staff in range(1, p['staves'] + 1):
            P = stream.PartStaff() if p['staves'] > 1 else stream.Part()
            group.append(P)
            P.id = f"{p['id']}-Staff{staff}" if p['staves'] > 1 else p['id']
            P.partName = p['name']
            for m in sc['measures']:
                M = stream.Measure(number=int(m['number']) if str(m['number']).isdigit() else m['i'] + 1)
                if m.get('repeat_start'):
                    M.leftBarline = bar.Repeat(direction='start')
                if m.get('repeat_end'):
                    M.rightBarline = bar.Repeat(direction='end', times=m['repeat_end'] + 1)
                for a in sc['attrs']:
                    if a['part'] == p['id'] and a['measure'] == m['i'] and (a.get('staff') in (None, staff)):
                        if 'clef' in a and a.get('staff') == staff:
                            M.insert(float(F(a['offset'])), CL.get(a['clef'], clef.TrebleClef)())
                        if 'key' in a:
                            M.insert(float(F(a['offset'])), key.KeySignature(a['key']))
                        if 'time' in a:
                            M.insert(float(F(a['offset'])), meter.TimeSignature(a['time']))
                if staff == 1 and p is sc['parts'][0]:
                    for t in sc['tempos']:
                        if t['measure'] == m['i']:
                            M.insert(float(F(t['offset'])), tempo.MetronomeMark(
                                number=t['bpm'], referent=duration.Duration(F(t['beat']))))
                evs = [e for e in sc['events'] if e['part'] == p['id'] and e['staff'] == staff and e['measure'] == m['i']]
                voices = sorted({e['voice'] for e in evs})
                targets = {}
                if len(voices) > 1 or p['staves'] > 1:
                    # v3.0 (rc3): voice numbers written per staff as 1-4 (staff 1), 5-8 (staff 2), ... - the OMR's
                    # ids (piano staff 2 used 1, 2, 5, 6, 7 over the piece) made MuseScore drop 165 left-hand notes
                    order = sorted(voices, key=lambda v: (int(v) if str(v).isdigit() else 99, str(v)))
                    for j, v in enumerate(order):
                        V = stream.Voice(id=str(4 * (staff - 1) + j + 1))
                        M.insert(0, V)
                        targets[v] = V
                # v3.0 (rc3, P0-05): grace notes are exported (rc2 skipped them: 7 lost in the real run). A grace takes
                # no time: it is inserted at the onset of the note it precedes, in the same voice, in its order
                # (.gN), before that note (music21 sorts graces first at one offset); slash and printed value kept.
                def gkey(e):
                    m_ = re.search(r'\.g(\d+)$', e['id'])
                    return (F(e['onset']), 0 if e.get('grace') else 1, int(m_.group(1)) if m_ else 0)
                for e in sorted(evs, key=gkey):
                    d = duration.Duration(F(e['dur']))
                    if e['grace']:
                        d = duration.Duration(type=e.get('type') or 'eighth', dots=int(e.get('dots') or 0))
                    if e['rest']:
                        el = note.Rest(duration=d)
                    else:
                        ns = []
                        for n in e['notes']:
                            N = note.Note(pitch.Pitch(step=n['step'], octave=n['octave'], accidental=n['alter'] or None))
                            if n['alter'] == 0 and n.get('printed') == 0:
                                N.pitch.accidental = pitch.Accidental('natural')
                            if N.pitch.accidental is not None:
                                N.pitch.accidental.displayStatus = n.get('printed') is not None
                            if n.get('tie'):
                                N.tie = tie.Tie(n['tie'])
                            ns.append(N)
                        el = chord.Chord(ns, duration=d) if len(ns) > 1 else ns[0]
                        if len(ns) == 1:
                            el.duration = d
                        if e['grace']:
                            el = el.getGrace(appoggiatura=False)
                            el.duration.slash = bool(e.get('grace_slash'))
                    for ly in e.get('lyrics', []):
                        el.addLyric(ly['text'], lyricNumber=ly['verse'])
                        el.lyrics[-1].syllabic = ly.get('syllabic')
                    (targets.get(e['voice'], M)).insert(float(F(e['onset'])), el)
                P.append(M)
            s.insert(0, P)
        if len(group) > 1:
            # v3.0 (rc3): the staves of one instrument are ONE MusicXML part with <staves>N</staves>; without a
            # staff group music21 wrote the piano as two separate parts both called "Pno"
            from music21 import layout
            s.insert(0, layout.StaffGroup(group, name=p['name'], symbol='brace', barTogether=True))
    return s


def with_reviewed_lyrics(sc, lyr):
    """3.0 real run: a copy of the score whose lyrics are the reviewed lines of lyrics_final.json (verse from a
    '|vN' key suffix, syllabic from the hyphens across a part's lines in reading order); OMR/OCR lyric text is
    dropped - the formal MusicXML must not ship 'D00' for 'Doo'."""
    import copy
    out = copy.deepcopy(sc)
    by_ev = {e['id']: e for e in out['events']}
    by_note = {n['id']: e for e in out['events'] for n in e['notes']}
    for e in out['events']:
        e['lyrics'] = []

    def order(k):
        p_, pg_, s_ = (k.split('|') + ['', '', ''])[:3]
        return (p_, int(pg_) if pg_.isdigit() else 0, s_, k)
    prev_hy = {}
    for k in sorted((k for k in (lyr or {}) if not k.startswith('_')), key=order):
        verse = int(k.rsplit('|v', 1)[1]) if '|v' in k else 1
        pv = (k.split('|')[0], verse)
        for t in lyr[k].get('syllables') or []:
            txt = (t.get('text') or '').strip()
            e = by_ev.get(t.get('note')) or by_note.get(t.get('note'))
            if not txt or txt == '_' or e is None:
                continue
            cont, hy = prev_hy.get(pv, False), bool(t.get('hy'))
            syl = 'middle' if cont and hy else 'end' if cont else 'begin' if hy else 'single'
            e['lyrics'].append(dict(verse=verse, text=txt, syllabic=syl))
            prev_hy[pv] = hy
    return out


def export_musicxml(sc, out, parts=None, internal=False):
    s = to_music21(sc, parts)
    from music21 import metadata as _md
    if s.metadata is None:
        s.metadata = _md.Metadata()
    s.metadata.title = sc.get('title') or s.metadata.title or ''
    s.metadata.composer = sc.get('composer') or ''      # 3.0: music21 otherwise prints its own name as composer
    if internal:
        s.metadata.movementName = (s.metadata.movementName or '') + ' [csa internal working file - not a release]'
    s.write('musicxml', fp=out)
    _voices_per_staff(out)
    return out


def _voices_per_staff(path):
    """v3.0 (rc3): music21 numbers the voices of a multi-staff part straight through (staff 1: 1-3, staff 2: 4),
    ignoring the Voice ids; MuseScore then put a left-hand voice 4 into the right hand and dropped its notes.
    Rewrite <voice> per measure as 1-4 on staff 1, 5-8 on staff 2 (the Finale/MuseScore convention). Only the
    labels change; which notes share a voice does not."""
    import xml.etree.ElementTree as ET
    raw = open(path, encoding='utf-8').read()
    head = raw[:raw.index('<score-partwise')] if '<score-partwise' in raw else ''
    root = ET.fromstring(raw)
    changed = False
    for P in root.findall('part'):
        if not any(n.find('staff') is not None for n in P.iter('note')):
            continue
        for M in P.findall('measure'):
            seen = {}
            for n in M.findall('note'):
                v = n.find('voice')
                if v is None:
                    continue
                st = int(n.findtext('staff') or 1)
                seen.setdefault(st, [])
                if v.text not in seen[st]:
                    seen[st].append(v.text)
            for n in M.findall('note'):
                v = n.find('voice')
                if v is None:
                    continue
                st = int(n.findtext('staff') or 1)
                new = str(4 * (st - 1) + seen[st].index(v.text) + 1)
                if v.text != new:
                    v.text = new; changed = True
    if changed:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(head + ET.tostring(root, encoding='unicode'))


def _sig(sc, parts=None, mrange=None):
    """what a MusicXML round trip must keep: per part, (measure, onset, sounding-relevant pitch, duration, tie)"""
    from collections import Counter
    sel = set(parts or [p['id'] for p in sc['parts']])
    c = Counter()
    for e in sc['events']:
        if e['part'] not in sel or (mrange and not mrange[0] <= e['measure'] <= mrange[1]):
            continue
        if e.get('grace'):      # v3.0 (rc3): rc2 skipped graces here, so the exporter could drop them unnoticed
            for n in e['notes']:
                c[(e['part'], e['measure'], str(F(e['onset'])), 'grace', music.midi_number(n['step'], n['octave'], n['alter']))] += 1
            continue
        if e['rest']:
            if e.get('hidden'):   # v3.0 (rc3): a writer fill-in for a voice that starts late (print-object="no")
                continue
            c[(e['part'], e['measure'], str(F(e['onset'])), 'rest', str(F(e['dur'])))] += 1
        for n in e['notes']:
            c[(e['part'], e['measure'], str(F(e['onset'])),
               'x' + str(n.get('perc_key')) if n.get('unpitched') else music.midi_number(n['step'], n['octave'], n['alter']),
               str(F(e['dur'])))] += 1
    return c


def cmd_export_formal(a, sc, parts):
    import release as REL, tempfile
    from collections import Counter
    from common import load_job
    from midi import resolve_parts
    if not a.job:
        die('--formal needs --job job.json')
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    sel = resolve_parts(sc, parts) if parts else [p['id'] for p in sc['parts']]
    try:
        R = REL.Release(root, job, 'musicxml', [os.path.abspath(a.out)], parts=sel, level=a.release, allow_draft=a.draft)
    except REL.ReleaseError as ex:
        die(str(ex))
    with R:
        gate = R.preflight(sc)
        for b in gate['blockers'][:12]:
            print(f'  blocker {b["code"]}: {b["message"]}')
        if not gate['ok'] and not a.draft:
            R.commit(dict(kind='musicxml'))
            die('BLOCKED: MusicXML release gate failed (or --draft)', EXIT_BLOCKED)
        cand = R.candidate(a.out)
        lp = wpath(job, 'lyrics_final.json')
        lyr = json.load(open(lp)) if os.path.exists(lp) else {}
        export_musicxml(with_reviewed_lyrics(sc, lyr), cand, sel)
        # readback: re-import the candidate and compare every note (part order kept by the export)
        back = import_musicxml(cand, [(p['name'], p['staves']) for p in sc['parts'] if p['id'] in sel])
        idmap = {f'P{k + 1}': pid for k, pid in enumerate(sel)}
        for e in back['events']:
            e['part'] = idmap.get(e['part'], e['part'])
        want, got = _sig(sc, sel), _sig(back, sel)
        diff = (want - got) + (got - want)
        # v3.0 (rc3, P0-06): an independent reader (xml.etree, no music21) compares every note class with the
        # canonical score - pitch, onset, duration, chords, rests, graces, ties, staves, voices, lyrics, accidentals
        import mxlcheck
        ind = mxlcheck.check(sc, cand, sel, lyr)
        R.verified(a.out, not diff and not ind, dict(differences=len(diff), independent_differences=len(ind)))
        by_cls = dict(Counter(x[0] for x in ind))
        res = R.commit(dict(kind='musicxml', parts=sel, readback_differences=sum(diff.values()),
                            independent_readback=dict(differences=len(ind), classes=by_cls, examples=[list(x) for x in ind[:10]]),
                            lyrics='lyrics_final.json (reviewed lines)' if lyr else 'none (no reviewed lyrics)',
                            note='written pitch for transposing parts (MusicXML <transpose> kept); ottava as sounding '
                                 'notes with the octave-shift'),
                       ([f'readback differs at {sum(diff.values())} notes: {list(diff)[:3]}'] if diff else []) +
                       ([f'independent read-back: {len(ind)} differences {by_cls}: {ind[:2]}'] if ind else []))
    for m in res['outputs']:
        print(f'  {res["status"]}: {m["path"]}')
    for pr in res.get('problems') or []:
        print('  problem:', pr)
    if res['status'] not in ('FINAL', 'CHECKED'):
        print(f'NOT RELEASED ({res["status"]})')
        sys.exit(EXIT_BLOCKED)


# ----------------------------------------------------------------------------- CLI
def table(sc, part=None, mrange=None):
    rows = []
    for e in sorted(sc['events'], key=lambda e: (e['part'], e['staff'], e['measure'], e['voice'], F(e['onset']))):
        if part and e['part'] != part and part != next((p['name'] for p in sc['parts'] if p['id'] == e['part']), None):
            continue
        if mrange and not (mrange[0] <= e['measure'] <= mrange[1]):
            continue
        pit = 'rest' if e['rest'] else ' '.join(music.pitch_str(n['step'], n['alter'], n['octave']) +
                                                 ({'start': '~', 'continue': '~', 'stop': ''}.get(n.get('tie'), '') if n.get('tie') else '')
                                                 for n in e['notes'])
        rows.append(f"{e['part']:4s} s{e['staff']} m{e['measure']:<3d} v{e['voice']} on={e['onset']:>5s} dur={e['dur']:>5s} "
                    f"{('T' + e['tuplet']) if e.get('tuplet') else '':5s} {pit:28s} {e['id']}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('import'); p.add_argument('files', nargs='+'); p.add_argument('--out', required=True)
    p.add_argument('--parts', default=''); p.add_argument('--pages', default='', help='page number of each file')
    p.add_argument('--engine', default='file')
    p = sp.add_parser('apply'); p.add_argument('score'); p.add_argument('corrections'); p.add_argument('--out', default='')
    p.add_argument('--scope', default='octave')
    p.add_argument('--root', default='', help='job folder (evidence paths are relative to it; default: parent of work/)')
    p.add_argument('--reviewer', default='')
    p = sp.add_parser('export'); p.add_argument('score'); p.add_argument('out'); p.add_argument('--parts', default='')
    p.add_argument('--formal', action='store_true', help='3.0: a deliverable MusicXML - released through release.py '
                   '(plan, gate incl. playback review, readback by re-import, lineage). Without it the export is an '
                   'internal working file: written only under work/, stamped "internal" in its identification')
    p.add_argument('--job', default=''); p.add_argument('--release', default='final', choices=['final', 'checked'])
    p.add_argument('--draft', action='store_true')
    p = sp.add_parser('show'); p.add_argument('score'); p.add_argument('--part', default=''); p.add_argument('--measures', default='')
    a = ap.parse_args()
    if a.cmd == 'import':
        names = parse_layout(a.parts) or None
        pages = [int(x) for x in a.pages.split(',') if x.strip()] or [None] * len(a.files)
        if len(pages) != len(a.files):
            die('--pages needs one page number per file')
        scores, base = [], 0
        for f, pg in zip(a.files, pages):
            sc = import_musicxml(f, names, pg, a.engine, base)
            base += len(sc['measures'])
            scores.append(sc)
        sc = concat(scores)
        save(sc, a.out)
        print(f'{len(sc["parts"])} parts, {len(sc["measures"])} measures, {len(sc["events"])} events -> {a.out}')
    elif a.cmd == 'apply':
        sc = load(a.score)
        ops = json.load(open(a.corrections, encoding='utf-8'))
        root = a.root or os.path.dirname(os.path.dirname(os.path.abspath(a.score)))
        errs, touched = apply_ops(sc, ops, a.scope, job_root=root, reviewer=a.reviewer or None)
        for e in errs:
            print('ERROR', e)
        if errs:
            print('nothing written: fix the corrections first')
            sys.exit(EXIT_BLOCKED)
        save(sc, a.out or a.score)
        print(f'applied; measures touched {sorted(touched)[:20]} -> {a.out or a.score}')
    elif a.cmd == 'export':
        sc = load(a.score)
        parts = [x for x in a.parts.split(',') if x] or None
        if a.formal:
            cmd_export_formal(a, sc, parts)
        else:
            work = os.path.dirname(os.path.abspath(a.score))
            if not os.path.abspath(a.out).startswith(work + os.sep):
                die(f'an internal export is written under {work}/ only (a deliverable needs --formal --job job.json)')
            export_musicxml(sc, a.out, parts, internal=True)
            print('written (internal working file, not a deliverable)', a.out)
    elif a.cmd == 'show':
        sc = load(a.score)
        mr = None
        if a.measures:
            lo, _, hi = a.measures.partition('-')
            mr = (int(lo), int(hi or lo))
        print('\n'.join(table(sc, a.part or None, mr)))


if __name__ == '__main__':
    main()
