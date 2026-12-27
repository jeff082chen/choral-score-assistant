"""The voices as a score a notation program opens (MusicXML): one staff for every voice, in the order of the score,
with what a MIDI file cannot hold: the names of the notes as printed (D flat, not C sharp), the clef (a tenor's
treble clef that sounds an octave lower), the key and time signatures and their changes, repeat signs and first
endings, fermatas, grace notes. A voice that divides stands as chords on its staff, as it is printed; lines of
different rhythm are two voices of the staff. Not written: the accompaniment, words, slurs, expression marks.

The bars are the written ones, each once (the MIDI files hold them as played). A bar whose notes do not fill its
length, or run over it, is written as read: the program then shows it as too short or too long."""
import os
from fractions import Fraction as F
from xml.sax.saxutils import escape

DIV = 10080             # divisions of a quarter note: every length of the readings is a whole number of them
TYPES = [(F(8), 'breve'), (F(4), 'whole'), (F(2), 'half'), (F(1), 'quarter'), (F(1, 2), 'eighth'), (F(1, 4), '16th'),
         (F(1, 8), '32nd'), (F(1, 16), '64th')]
TUPLETS = [(3, 2), (5, 4), (6, 4), (7, 4)]
SHARPS = [('C', 0), ('C', 1), ('D', 0), ('D', 1), ('E', 0), ('F', 0), ('F', 1), ('G', 0), ('G', 1), ('A', 0), ('A', 1), ('B', 0)]


def plain(d):
    """a length one note can have -> (type, dots) or None"""
    for base, name in TYPES:
        for dots in (0, 1, 2):
            if base * (2 - F(1, 2 ** dots)) == d:
                return name, dots
    return None


def pieces(d):
    """a length as the notes that are written for it, tied when it takes more than one
    -> [(length, type | None, dots, (actual, normal) | None)]"""
    if plain(d):
        return [(d, *plain(d), None)]
    for a, n in TUPLETS:
        if d.denominator % (a if a != 6 else 3) == 0 and plain(d * a / n):
            return [(d, *plain(d * a / n), (a, n))]
    out, left = [], d
    while left > 0 and len(out) < 8:
        fit = [(base * (2 - F(1, 2 ** dots)), name, dots) for base, name in TYPES for dots in (0, 1)
               if base * (2 - F(1, 2 ** dots)) <= left]
        if not fit:
            break
        x = max(fit)
        out.append((x[0], x[1], x[2], None)); left -= x[0]
    if left > 0:                # a length no note has: written by its length alone
        out.append((left, None, 0, None))
    return out


def clefs(fused, voices):
    """-> {(system index, voice): (sign, line, octave change)}: the clef of the staff the voice is on"""
    out = {}
    for si, (s, vs) in enumerate(zip(fused['systems'], voices['systems'])):
        for st, role in zip(s['staves'], vs['staves']):
            c = st.get('clef') or ['G', 2, 0]
            for v in role.get('voices') or []:
                out.setdefault((si, v), (c[0], int(c[1]), int(st.get('shift') or 0)))
    return out


def bar_xml(events, L, state, t0):
    """the notes of one voice in one bar -> xml lines. events: [dict(onset, dur, notes [(midi, tie)], spell, fermata,
    grace)]; state: {'ties': {midi: where its tie ends}}; t0: where the bar begins"""
    # grace notes stand before their note, which gets back the time they took from it
    evs, waiting = [], []
    for e in sorted(events, key=lambda e: (e['onset'], not e.get('grace'))):
        if e.get('grace'):
            waiting.append(e); continue
        on, dur, g = e['onset'], e['dur'], []
        if waiting and waiting[-1]['onset'] + waiting[-1]['dur'] == on:
            g = [x for x in waiting]; dur += on - g[0]['onset']; on = g[0]['onset']
        waiting = []
        evs.append(dict(onset=on, dur=dur, notes=list(e['notes']), spell=dict(e.get('spell') or {}), fermata=e.get('fermata'),
                        graces=[(n[0], x.get('spell') or {}) for x in g for n in x['notes']]))
    chords = []
    for e in evs:                               # notes that begin and end together are one chord
        if e['onset'] >= L:
            continue
        e['dur'] = min(e['dur'], L - e['onset'])
        same = next((c for c in chords if c['onset'] == e['onset'] and c['dur'] == e['dur']), None)
        if same:
            same['notes'] += [n for n in e['notes'] if n[0] not in {m for m, _ in same['notes']}]; same['spell'].update(e['spell'])
            same['fermata'] = same['fermata'] or e['fermata']
        else:
            chords.append(e)
    layers = []                                 # lines of different rhythm: each its own voice of the staff
    for c in sorted(chords, key=lambda c: (c['onset'], -max(m for m, _ in c['notes']))):
        for lay in layers:
            if lay[-1]['onset'] + lay[-1]['dur'] <= c['onset']:
                lay.append(c); break
        else:
            layers.append([c])
    out = []
    if not layers:
        return [f'<note><rest measure="yes"/><duration>{int(L * DIV)}</duration><voice>1</voice></note>']

    def pitch(m, spell):
        if m < 0:
            return '<unpitched><display-step>B</display-step><display-octave>4</display-octave></unpitched>'
        p = spell.get(m)
        step, alter, octv = (p[0], int(p[1]), int(p[2])) if p else (*SHARPS[m % 12], m // 12 - 1)
        return f'<pitch><step>{step}</step>' + (f'<alter>{alter}</alter>' if alter else '') + f'<octave>{octv}</octave></pitch>'

    def gap(d, k):
        if k:                                   # a second line that is silent is not written as rests
            out.append(f'<forward><duration>{int(d * DIV)}</duration></forward>'); return
        for x, typ, dots, _ in pieces(d):
            out.append(f'<note><rest/><duration>{int(x * DIV)}</duration><voice>1</voice>'
                       + (f'<type>{typ}</type>' if typ else '') + '<dot/>' * dots + '</note>')

    for k, lay in enumerate(layers):
        if k:
            out.append(f'<backup><duration>{int(L * DIV)}</duration></backup>')
        at = F(0); run = None                   # run: the tuplet being written [(actual, normal), its length so far]
        for ci, c in enumerate(lay):
            if c['onset'] > at:
                gap(c['onset'] - at, k)
            for m, spell in c['graces']:
                out.append(f'<note><grace slash="yes"/>{pitch(m, spell)}<voice>{k + 1}</voice><type>eighth</type></note>')
            parts = pieces(c['dur']); t = t0 + c['onset']
            for pi, (x, typ, dots, tup) in enumerate(parts):
                marks = []
                if tup:
                    if not run or run[0] != tup:
                        run = [tup, F(0)]; marks.append('<tuplet type="start"/>')
                    run[1] += x
                    nxt = lay[ci + 1] if ci + 1 < len(lay) else None
                    more = nxt and nxt['onset'] == c['onset'] + c['dur'] and pieces(nxt['dur'])[0][3] == tup
                    if plain(run[1]) and plain(run[1])[1] == 0 or not more:
                        marks.append('<tuplet type="stop"/>'); run = None
                else:
                    run = None
                if c['fermata'] and pi == len(parts) - 1:
                    marks.append('<fermata/>')
                for ni, (m, tie) in enumerate(sorted(c['notes'])):
                    stop = pi > 0 or state['ties'].get(m) == t
                    start = pi < len(parts) - 1 or tie
                    if pi == len(parts) - 1:
                        if tie:
                            state['ties'][m] = t0 + c['onset'] + c['dur']
                        elif state['ties'].get(m) == t0 + c['onset']:
                            state['ties'].pop(m)
                    ties = ('<tie type="stop"/>' if stop else '') + ('<tie type="start"/>' if start else '')
                    tied = ('<tied type="stop"/>' if stop else '') + ('<tied type="start"/>' if start else '')
                    nots = tied + (''.join(marks) if ni == 0 else '')
                    out.append('<note>' + ('<chord/>' if ni else '') + pitch(m, c['spell']) + f'<duration>{int(x * DIV)}</duration>{ties}'
                               + f'<voice>{k + 1}</voice>' + (f'<type>{typ}</type>' if typ else '') + '<dot/>' * dots
                               + (f'<time-modification><actual-notes>{tup[0]}</actual-notes><normal-notes>{tup[1]}</normal-notes></time-modification>' if tup else '')
                               + ('<notehead>x</notehead>' if m < 0 else '')
                               + (f'<notations>{nots}</notations>' if nots else '') + '</note>')
                t += x
            at = c['onset'] + c['dur']
        if at < L and not k:
            gap(L - at, k)
    return out


def times(b):
    """how often a repeat is played, where that is not twice"""
    return f' times="{b["times"]}"' if b.get('times', 2) != 2 else ''


def endings(bars, i):
    """the brackets of the endings at bar i -> (what stands on its left bar line, on its right one). A first ending is
    numbered by every time the repeat is played but the last ("1", "1, 2" of three); the bar behind it is under the
    bracket of the last time, which programs need to leave the first ending out."""
    first = lambda k: 0 <= k < len(bars) and bars[k].get('ending')
    mark = lambda n, kind: f'<ending number="{n}" type="{kind}"/>'
    if first(i):
        n = ', '.join(str(k) for k in range(1, next((b for b in bars[i:] if b.get('repeat_end')), {}).get('times', 2)))
        return '' if first(i - 1) else mark(n, 'start'), '' if first(i + 1) else mark(n, 'stop')
    if first(i - 1):
        n = bars[i - 1].get('times', 2)
        return mark(n, 'start'), mark(n, 'discontinue')
    return '', ''


def jump_signs(jumps):
    """the signs of the jumps -> ({bar: what stands at its beginning}, {bar: what stands at its end})"""
    start, end = {}, {}
    def put(where, i, shown, sound):
        where.setdefault(i, []).append(f'<direction placement="above"><direction-type>{shown}</direction-type><sound {sound}/></direction>')
    for n, j in enumerate(jumps, 1):
        capo = j['to'] == 0
        if not capo:
            put(start, j['to'], '<segno/>', f'segno="{n}"')
        if 'coda_to' in j:
            put(end, j['coda_from'], '<words>To Coda</words>', f'tocoda="{n}"'); put(start, j['coda_to'], '<coda/>', f'coda="{n}"')
        if 'stop' in j:
            put(end, j['stop'], '<words>Fine</words>', 'fine="yes"')
        words = ('D.C.' if capo else 'D.S.') + (' al Coda' if 'coda_to' in j else ' al Fine' if 'stop' in j else '') + (' (with repeats)' if j['repeats'] else '')
        put(end, j['after'], f'<words>{words}</words>', 'dacapo="yes"' if capo else f'dalsegno="{n}"')
    return start, end


def write(path, title, names, bars, per_voice, fused, voices, tempo=None, dynamics=None, jumps=()):
    """names: the voices to write, in the order of the score; bars, per_voice: export.build's;
    dynamics: {(voice, bar index): [(onset, mark)]} when they were read; jumps: the D.S. / D.C. the user wrote out
    (playing_order.said_order)"""
    at_start, at_end = jump_signs(jumps)
    kept = [(i, b) for i, b in enumerate(bars) if not b.get('left_out')]          # the others are not written, and these keep their numbers
    where = clefs(fused, voices)
    si_of = {(s['page'], s['system']): i for i, s in enumerate(fused['systems'])}
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">',
         '<score-partwise version="4.0">', f'<work><work-title>{escape(title)}</work-title></work>', '<part-list>']
    for k, v in enumerate(names):
        x.append(f'<score-part id="P{k + 1}"><part-name>{escape(v)}</part-name></score-part>')
    x.append('</part-list>')
    for k, v in enumerate(names):
        x.append(f'<part id="P{k + 1}">')
        state = dict(ties={}); key = metre = clef = None; t0 = F(0)
        base = v.rstrip('0123456789')
        for j, (i, b) in enumerate(kept):
            x.append(f'<measure number="{i + 1}">')
            si = si_of.get((b['page'], b['system']))
            if j and (b['page'], b['system']) != (kept[j - 1][1]['page'], kept[j - 1][1]['system']):
                x.append('<print new-system="yes"/>')
            opens, closes = endings([y for _, y in kept], j)
            if b.get('repeat_start') or opens:
                x.append('<barline location="left">' + ('<bar-style>heavy-light</bar-style>' if b.get('repeat_start') else '') + opens
                         + ('<repeat direction="forward"/>' if b.get('repeat_start') else '') + '</barline>')
            a = ['<divisions>%d</divisions>' % DIV] if not j else []
            if (b.get('key') or 0) != key:
                key = b.get('key') or 0; a.append(f'<key><fifths>{key}</fifths></key>')
            if b.get('metre') and b['metre'] != metre:
                metre = b['metre']; a.append(f'<time><beats>{metre[0]}</beats><beat-type>{metre[1]}</beat-type></time>')
            c = where.get((si, v)) or where.get((si, base)) or clef or ('G', 2, 0)
            if c != clef:
                clef = c
                a.append(f'<clef><sign>{c[0]}</sign><line>{c[1]}</line>' + (f'<clef-octave-change>{c[2]}</clef-octave-change>' if c[2] else '') + '</clef>')
            if a:
                x.append('<attributes>' + ''.join(a) + '</attributes>')
            if not j and tempo:
                x.append(f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>{int(tempo)}</per-minute>'
                         f'</metronome></direction-type><sound tempo="{int(tempo)}"/></direction>')
            x += at_start.get(i, [])
            marks = sorted((dynamics or {}).get((v, i)) or (dynamics or {}).get((base, i)) or [])
            if marks and marks[0][0] > 0 or len(marks) > 1:     # a mark inside the bar stands at its place in time
                for on, m in marks:
                    x.append(f'<direction placement="below"><direction-type><dynamics><{m}/></dynamics></direction-type>'
                             f'<offset>{int(on * DIV)}</offset></direction>')
            elif marks:
                x.append(f'<direction placement="below"><direction-type><dynamics><{marks[0][1]}/></dynamics></direction-type></direction>')
            x += bar_xml(per_voice[v][i], b['L'], state, t0) + at_end.get(i, [])
            if b.get('repeat_end') or closes:
                x.append('<barline location="right">' + ('<bar-style>light-heavy</bar-style>' if b.get('repeat_end') else '') + closes
                         + (f'<repeat direction="backward"{times(b)}/>' if b.get('repeat_end') else '') + '</barline>')
            x.append('</measure>')
            t0 += b['L']
        x.append('</part>')
    x.append('</score-partwise>')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w', encoding='utf-8').write('\n'.join(x) + '\n')
