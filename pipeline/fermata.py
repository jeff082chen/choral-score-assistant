"""The fermatas of a bar that one engine alone read, and what the user says about fermatas.

A fermata slows every voice. Where all the fermatas of a bar, on all its staves, were read by Audiveris alone (homr read none at these moments and the image
shows none by its shape), more of them are other signs than fermatas: such a bar is not held, and is put to the user (rules: fermata-alone, fermata-alone-told).
fuse.py writes them down in the system: "fermatas_left": [{"col", "staff", "onset"}], with "notes": [their places among the notes and rests of the bar on that staff]
where others begin there that had none.

An answer about a bar is kept by its place in answers.json, what was said of it in this order:

  "fermatas": {"p2.s1.b0": [{"has": false}, {"has": true, "onset": "2", "staves": [0], "voices": ["S"]}]}

without "onset": the whole bar; without "staves": every staff; with "note" ("Bb2", "rest") that one alone. fuse.py carries it out last (rules: fermata-answered).

Where a fermata was read at the moment the user names, on the staves they name, it is that one they mean: it goes back on the notes and rests it was read on, and on
no other that begins there (a sign over a rest of the whole bar is not one over the first beat another voice sings beside it). Where none was read, it goes on all of
them. What was read in a bar with an answer is kept in the system for this: "fermatas_read": {bar: [[staff, place, value]]}."""
import re
from fractions import Fraction as F
import bars as BAR
import breves, note_edits, playing_order, rules
from note_edits import quarters


def _at(b):
    """{moment: 'seen', or the engines that read a fermata there} of the fermatas a staff's bar is adopted with"""
    out = {}
    for e in BAR.adopted(b) or []:
        if e.get('fermata'):
            read = {n for n in BAR.ENGINES if any(x.get('fermata') and F(x['onset']) == F(e['onset']) for x in BAR.reading(b, n) or [])}
            out[F(e['onset'])] = 'seen' if 'seen' in (e['fermata'], out.get(F(e['onset']))) else read
    return out


def _clear(b, on=None):
    b['events'] = [dict(e, fermata=False) if e.get('fermata') and on in (None, F(e['onset'])) else e for e in BAR.adopted(b) or []]


def alone(systems):
    """the bars whose fermatas Audiveris alone read are not held; written down in their systems -> how many bars"""
    n = 0
    for s in systems:
        left = []
        for c in range(s['ncol']):
            have = [(k, st['bars'][c], _at(st['bars'][c])) for k, st in enumerate(s['staves']) if c < len(st['bars'])]
            if any(x for *_, x in have) and all(by == {'audiveris'} for *_, x in have for by in x.values()):
                n += 1
                for k, b, x in have:
                    for on in sorted(x):
                        there = [(i, bool(e.get('fermata'))) for i, e in enumerate(BAR.adopted(b)) if F(e['onset']) == on]; have_it = [i for i, it in there if it]
                        left.append(dict(col=c, staff=k, onset=str(on), **(dict(notes=have_it) if len(have_it) < len(there) else {})))
                    if x:
                        _clear(b)
        if left:
            s['fermatas_left'] = left
    return n


def holding(s, c):
    """[(staff, note or rest)] a bar is held at. A rest too: the pause is the same. Over a rest of the whole bar the sign is printed in the middle of the bar and
    says no beat: where another staff has one later, the bar is held from there (rules: fermata-whole-rest). What the user said stays"""
    at = [(k, e) for k, st in enumerate(s['staves']) for e in BAR.adopted(st['bars'][c]) or [] if e.get('fermata')]
    whole = lambda e: e.get('whole_rest') and e['fermata'] != 'said'
    begins = [on for on, _ in _spans([e for _, e in at if not whole(e)])]; later = bool(begins) and min(begins) > 0
    return [(k, e) for k, e in at if not (later and whole(e))] if rules.on('fermata-whole-rest') else at


def together(spans, said=()):
    """of the fermatas [(from, to)], those the files are slow for: of several that end at one moment the last to begin, as all stop together there and a
    longer note beside it is only held on (rules: fermata-end-together). said: spans the user asked for from their beginning, which stay"""
    last = {}
    for a, b in spans:
        last[b] = max(a, last.get(b, a))
    return {(a, b) for a, b in spans if last[b] == a or not rules.on('fermata-end-together')} | set(said)


def _spans(events):
    """{(from, to)} in the bar: where these notes and rests, each with a fermata, make the files slow"""
    of = lambda es: {(F(e['onset']), F(e['onset']) + F(e['dur'])) for e in es}
    return together(of(events), of(e for e in events if e['fermata'] == 'said'))


def said_whole(s, c):
    """[(from, how long)] of the fermatas the user says are over a rest of the whole bar"""
    return sorted({(F(e['onset']), F(e['dur'])) for _, e in holding(s, c) if e['fermata'] == 'said'})


def _is(e, note):
    """whether a note or a rest is the one the user names: 'rest', or a pitch with its octave"""
    return bool(e.get('rest')) if note == 'rest' else [list(p) for p in e.get('pitches') or []].count(note_edits.pitches(note)[0]) > 0


def _there(s, c, on, staves=None, note=None):
    """[(staff, place among the notes and rests of the bar)] of what begins at that moment of a bar"""
    return [(k, i) for k, st in enumerate(s['staves']) if staves is None or k in staves
            for i, e in enumerate(BAR.adopted(st['bars'][c]) or []) if F(e['onset']) == on and (not note or _is(e, note))]


def _read(s, c):
    """the fermatas of a bar as they were read: ({(staff, place): value} of those it is held at, {(staff, place)} of those that were left out)"""
    kept = (s.get('fermatas_read') or {}).get(str(c))
    held = {(k, i): v for k, i, v in kept} if kept is not None else {(k, i): e['fermata'] for k, st in enumerate(s['staves']) for i, e in enumerate(BAR.adopted(st['bars'][c]) or []) if e.get('fermata')}
    left = {(x['staff'], i) for x in s.get('fermatas_left') or [] if x['col'] == c for _, i in _there(s, c, F(x['onset']), [x['staff']]) if i in x.get('notes', [i])}
    return held, left


def _meant(s, c, x):
    """the notes and rests one thing the user said is about: [(staff, place)]"""
    if 'onset' not in x:
        return [(k, i) for k, st in enumerate(s['staves']) if k in x.get('staves', [k]) for i, _ in enumerate(BAR.adopted(st['bars'][c]) or [])]
    at = _there(s, c, F(x['onset']), x.get('staves'), x.get('note'))
    if not x['has']:
        return at
    held, left = _read(s, c); return [z for z in at if z in held or z in left] or at


def _with(s, c, given):
    """{(staff, place): value} of the fermatas a bar has with what the user said of it"""
    now = dict(_read(s, c)[0])
    for x in given:
        for k, i in _meant(s, c, x):
            if x['has']:
                now[k, i] = 'said' if BAR.adopted(s['staves'][k]['bars'][c])[i].get('whole_rest') else True
            else:
                now.pop((k, i), None)
    return now


def _laid(b, k, now):
    """the notes and rests of a staff's bar with these fermatas and no others"""
    return [dict(e, fermata=now[k, i]) if (k, i) in now else dict(e, fermata=False) if e.get('fermata') else e for i, e in enumerate(BAR.adopted(b) or [])]


def answered(systems, said):
    """what the user said of the fermatas (answers.json "fermatas") -> how many bars"""
    n = 0
    for s in systems:
        for c in range(s['ncol']):
            given = (said or {}).get(f'p{s["page"]}.s{s["system"]}.b{c}') or []
            if given:
                n += 1; read = _read(s, c)[0]; now = _with(s, c, given)
                s.setdefault('fermatas_read', {})[str(c)] = [[k, i, v] for (k, i), v in sorted(read.items())]
                for k in {k for k, _ in (*read, *now)}:
                    s['staves'][k]['bars'][c]['events'] = _laid(s['staves'][k]['bars'][c], k, now)
    return n


def slow(s, c):
    """[(from, to)] in quarter notes from the start of the bar: where the files are slow in it, as export.py has it (the end of a shorter note ends it for all)"""
    at = {}
    for on, end in sorted(_spans([e for _, e in holding(s, c)])):
        at[on] = True; at[end] = False
    out = []
    for x, y in zip(sorted(at), sorted(at)[1:]):
        if at[x]:
            out = out[:-1] + [(out[-1][0], y)] if out and out[-1][1] == x else out + [(x, y)]
    return out


def _slow_words(spans, length):
    """where the files are slow in a bar, in words"""
    end = lambda y: 'the end of the bar' if y >= F(length) else f'beat {quarters(y + 1)}'
    return 'The files are slow from ' + ' and from '.join(f'beat {quarters(a + 1)} to {end(b)}' for a, b in spans)


def _called(e):
    """a note or a rest, in words"""
    return 'the rest of the whole bar' if e.get('whole_rest') else f'the rest of {quarters(F(e["dur"]))} quarter note{"s" * (F(e["dur"]) != 1)}' if e.get('rest') else ' and '.join(note_edits.name(p) for p in e['pitches'])


def _line(s, c, n, k, i, who):
    """the line that names one note or rest of a bar, as it can be handed in; a keyboard has no voice to name"""
    e = BAR.adopted(s['staves'][k]['bars'][c])[i]; v = who[k].split('+')[0]; v = v + ' ' if re.fullmatch(playing_order._VOICE, v) else ''
    return f'"bar {n} beat {quarters(F(e["onset"]) + 1)} {v}{"rest" if e.get("rest") else note_edits.name(e["pitches"][0])} has a fermata"'


def _marked(s, c, marks):
    """the bar c of a system with these fermatas and no others, for slow and holding"""
    return dict(staves=[dict(bars={c: dict(st['bars'][c], events=_laid(st['bars'][c], k, marks))}) for k, st in enumerate(s['staves'])])


def _still(s, c, given, who):
    """for the reply to "no fermata": where the files are slow in the bar with all that is said of it, which fermatas that comes from, and why they do not go by
    the others that are left; '' where they are not slow"""
    now = _marked(s, c, _with(s, c, given)); here = holding(now, c); count = _spans([e for _, e in here])
    if not here:
        return ''
    at = lambda es: sorted({(F(e['onset']), k) for k, e in es}); used = at([(k, e) for k, e in here if (F(e['onset']), F(e['onset']) + F(e['dur'])) in count])
    early = [z for z in at(here) if z not in used]; over = [z for z in at([(k, e) for k, st in enumerate(now['staves']) for e in st['bars'][c]['events'] if e.get('fermata') and not any(e is x for _, x in here)]) if z not in used]
    return (f'{_slow_words(slow(now, c), s["lengths"][c])}, for the fermatas that are left there: {_on(used, who)}'
            + (f'. Left too: {_on(early, who)}. That note ends together with one that begins later and has a fermata too, and the files slow down from the last of them to begin' if early else '')
            + (f'. Left too: {_on(over, who)}, over a rest of the whole bar. The sign says no beat there, so the files go by the others' if over else ''))


def _done(s, c, n, x, given, who):
    """for the reply, what one answer marks and where the files are slow with all that is said of the bar: sentences"""
    before, now = _read(s, c)[0], _with(s, c, given); event = lambda k, i: BAR.adopted(s['staves'][k]['bars'][c])[i]; marked = _meant(s, c, x); by = {}
    for k, i in marked:
        by.setdefault(k, []).append(_called(event(k, i)))
    out = ['It is on ' + '; '.join(f'staff {k + 1} ({who[k]}): {" and ".join(v)}' for k, v in by.items())]
    of = lambda marks: slow(_marked(s, c, marks), c); spans = of(now)
    out.append(_slow_words(spans, s['lengths'][c]))
    others = [z for z in _there(s, c, F(x['onset'])) if z not in now]
    if set(now) == set(before) and spans == of(before):
        out.append('That is how it was read, so nothing changes')
        if others:
            out.append(f'To have another note or rest that begins there marked too, name its voice, its note, or both, as in {_line(s, c, n, *others[0], who)}')
    elif len(_there(s, c, F(x['onset']), x.get('staves'))) > 1 and not x.get('note'):
        out.append(f'More than one note or rest begins there. To have one of them alone marked, name its voice, its note, or both, as in {_line(s, c, n, *marked[0], who)}')
    return '. '.join(out)


def _rows(systems, voices):
    """{bar of the piece: (system, its column, its place, [who is on each staff at the end of the bar])}"""
    import questions
    out = {}
    for si, (s, row) in enumerate(zip(systems, playing_order.numbers(systems))):
        for c, n in enumerate(row):
            out[n] = (si, c, f'p{s["page"]}.s{s["system"]}.b{c}', [questions.now_named(questions.role_at(r, c, 99)) for r in voices['systems'][si]['staves']])
    return out


def _on(at, who):
    """[(moment, staff)] in words: 'beat 3 on staves 1 (S) and 2 (A)'"""
    by = {}
    for on, k in at:
        by.setdefault(on, set()).add(k)
    same = {}
    for on in sorted(by):
        same.setdefault(tuple(sorted(by[on])), []).append(on)
    words = lambda xs: ', '.join(xs[:-1]) + ' and ' + xs[-1] if len(xs) > 1 else xs[0]
    return '; '.join(f'beat{"s" * (len(ons) > 1)} {words([quarters(x + 1) for x in ons])} on '
                     + (f'all {len(ks)} staves' if len(ks) == len(who) > 1 else f'sta{"ves" if len(ks) > 1 else "ff"} {words([f"{k + 1} ({who[k]})" for k in ks])}') for ks, ons in same.items())


def _left(systems, voices, said):
    """the bars not held that the user said nothing of: [(number, system, page, where in words)]"""
    out = []; at = _rows(systems, voices)
    for n, (si, c, slot, who) in at.items():
        here = [(F(x['onset']), x['staff']) for x in systems[si].get('fermatas_left') or [] if x['col'] == c]
        if here and slot not in (said or {}):
            out.append((n, si, systems[si]['page'], _on(here, who)))
    return out


HOW = 'If a fermata is printed over one of these bars, say on which beat, in the form "bar N has a fermata on beat M", with the numbers for the letters: a beat is a quarter note, the first is 1. "bar N has no fermata" says that there is none, and the bar is not listed again.'


def asked(systems, voices, said):
    """one notice for every system with such a bar"""
    by = {}
    for n, si, page, where in _left(systems, voices, said) if rules.on('fermata-alone-told') else ():
        by.setdefault(si, []).append((n, page, where))
    return [dict(kind='fermata', rule='fermata-alone-told', system=si, page=xs[0][1], bar=xs[0][0],
                 note='A fermata was read by one of the two reading programs only, on every staff that has one: ' + '; '.join(f'bar {n}, {where}' for n, _, where in xs)
                      + f'. More often than not another sign stands there, so the files do not slow down in {"these bars" if len(xs) > 1 else "this bar"}') for si, xs in by.items()]


_BARS = r'(?:(?i:bars?)\s+' + breves._LIST + r'|第\s*' + breves._LIST.replace('?P<bars>', '?P<zh>') + r'\s*小節)'
_BEAT = r'(?:[\s,，]*(?i:(?:on|at)\s+)?(?i:beat)\s*(?P<beat{0}>\d+(?:\.\d+)?)|[\s,，的]*第\s*(?P<zhbeat{0}>\d+(?:\.\d+)?)\s*拍)?'
_WHO = r'(?:[\s,，的]*(?P<who>' + playing_order._VOICES + r'))?(?:[\s,，的]+(?P<note>(?i:the\s+)?(?i:rest)(?![A-Za-z])|休止符?|' + note_edits.PITCH + r'))?'
_SAID = [re.compile(r'(?<![A-Za-z])' + _BARS + _BEAT.format(1) + _WHO + r'\s*(?:(?i:ha(?:s|ve))\s+(?:(?P<no>(?i:no))\s+|(?i:an?\s+)?)(?i:fermatas?)(?![A-Za-z])|(?P<none>沒有|沒)?有?\s*(?:延長記號|延長符號))' + _BEAT.format(2)),
         re.compile(r'(?<![A-Za-z])' + _BARS + r'\s*(?P<back>(?i:fermatas?\s+as\s+read)(?![A-Za-z])|的?\s*(?:延長記號|延長符號)\s*照讀到的)')]


def take(said):
    """what the user wrote about fermatas, to be laid down when who sings which staff is known (put):
        bar 12 has no fermata                  (第 12 小節沒有延長記號); bars 12-13, 20 have no fermata
        bar 12 beat 3 has a fermata            (第 12 小節第 3 拍有延長記號); also: bar 12 has a fermata on beat 3
        bar 12 beat 3 S has a fermata          (第 12 小節第 3 拍 S 有延長記號)
        bar 12 beat 3 S C4 has a fermata       (第 12 小節第 3 拍 S C4 有延長記號): of what begins there, that note alone; also without the voice; "rest" (休止) for a rest
        bar 12 fermatas as read                (第 12 小節的延長記號照讀到的): takes back what was said of the bar
    -> ([what is asked for], the answer without it)"""
    out = []

    def one(m):
        g = m.groupdict(); ns = []
        for a, b in re.findall(r'(\d+)(?:\s*(?:-|–|to|到|至)\s*(\d+))?', g['bars'] or g['zh']):
            ns += range(int(a), int(b or a) + 1) if int(b or a) >= int(a) else [0]
        beats = [g[k] for k in ('beat1', 'zhbeat1', 'beat2', 'zhbeat2') if g.get(k)]
        out.append(dict(text=' '.join(m.group(0).split()), bars=ns, beats=beats, who=g.get('who'), note=g.get('note'), has=None if g.get('back') else not (g.get('no') or g.get('none')))); return ' '
    for p in reversed(_SAID):
        said = p.sub(one, said)
    return out, said


def _within(new, old):
    """whether a fermata the user places now is one of those an earlier answer placed at that moment, named more closely: it takes the place of that answer"""
    return (new['has'] and old['has'] and new.get('onset') == old.get('onset') and ('staves' not in old or set(new.get('staves') or ()) and set(new['staves']) <= set(old['staves']))
            and ('note' not in old or old['note'] == new.get('note')))


def put(asks, systems, voices, out, name):
    """lays what take found into the answers. voices: who is on each staff with this answer; name: a voice's name as the program has it (answer.staff_name)
    -> ([understood], [what could not be placed])"""
    if not asks:
        return [], []
    told, bad, later = [], [], []; at = _rows(systems, voices); slots = playing_order.slots(systems)
    for x in sorted(asks, key=lambda x: x['has'] is True):          # "none in bar 12" and "one on beat 3 of bar 12": that one alone
        why = None; items = []; what = x['text']
        gone = [n for n in x['bars'] if not 1 <= n <= len(slots)]; rest = [n for n in x['bars'] if n not in gone and n not in at]
        if gone or rest:
            why = f'no such bar in this piece (it has {len(slots)} bars as counted here)' if gone else f'bar {rest[0]} is itself a bar of rest an answer put in'
        elif len(x['beats']) > 1:
            why = 'please name one beat at a time'
        for n in x['bars'] if not why else ():
            si, c, slot, who = at[n]; s = systems[si]; L = F(s['lengths'][c]); on = F(x['beats'][0]).limit_denominator(48) - 1 if x['beats'] else None; item = dict(has=x['has'])
            here = sorted({F(e['onset']) for st in s['staves'] for e in BAR.adopted(st['bars'][c]) or []}); begin = ', '.join(quarters(y + 1) for y in here) or 'none'
            names = [name(v) for v in re.split(r'\s*(?:\+|,|，|、|&|\band\b|和|與|跟)\s*', x['who'])] if x['who'] else []
            note = 'rest' if x.get('note') and re.search(r'(?i)rest|休止', x['note']) else x.get('note'); holds = lambda v: any(v in w.split('+') for w in who)
            if x['who'] and not note and re.fullmatch(note_edits.PITCH, x['who']) and re.search(r'\d$', x['who']) and not holds(names[0]):
                names, note = [], x['who']          # "C4 has a fermata", and no voice of that name
            note = note if note in (None, 'rest') or note_edits.pitches(note)[0][2] is None else note_edits.name(note_edits.pitches(note)[0])
            ks = sorted({k for v in names for k, w in enumerate(who) if v in w.split('+')}); lost = [v for v in names if not holds(v)]
            if lost:
                why = f'bar {n}: no staff holds {", ".join(lost)} there. The staves are, from the top: {", ".join(who)}'
            elif F((out.get('lengths') or {}).get(slot) or L) != L:
                why = f'bar {n}: this answer gives the bar another length, and what is read in it can be another then. Say the length of the bar first, and the fermata in the next answer'
            elif x['has'] and on is None:
                why = f'please say on which beat, as "bar {n} has a fermata on beat M". Notes and rests begin there on beat {begin}'
            elif on is not None and not _there(s, c, on, ks or None):
                why = f'bar {n}: no note or rest{" of " + " and ".join(names) if names else ""} begins on beat {x["beats"][0]}. In this bar they begin on beat {begin}'
            elif note and note != 'rest' and note_edits.pitches(note)[0][2] is None:
                why = f'bar {n}: please say the octave of {note} too (C4 is middle C)'
            elif note and on is None:
                why = f'bar {n}: please say on which beat {note} begins'
            elif note and not _there(s, c, on, ks or None, note):
                why = f'bar {n}: {note} is not among what begins{" on the staff of " + " and ".join(names) if names else ""} on beat {x["beats"][0]}: ' + ', '.join(_called(BAR.adopted(s['staves'][k]['bars'][c])[i]) for k, i in _there(s, c, on, ks or None))
            elif x['has'] is None and slot not in (out.get('fermatas') or {}):
                why = f'bar {n}: nothing was said of its fermatas before, so there is nothing to take back'
            if why:
                break
            item.update({'onset': str(on)} if on is not None else {}, **(dict(staves=ks, voices=names) if names else {}), **(dict(note=note) if note else {})); items.append((n, slot, item))
        if why:
            bad.append(f'{what}: {why}'); continue
        have = out.setdefault('fermatas', {})
        for n, slot, item in items:
            if x['has'] is None:
                del have[slot]
            elif item == dict(has=False):
                have[slot] = [item]
            else:
                have[slot] = [y for y in have.get(slot) or [] if {**y, 'has': 0} != {**item, 'has': 0} and not _within(item, y)] + [item]
        if not have:
            del out['fermatas']
        bars = f'bar{"s" * (len(items) > 1)} {breves.listed([n for n, *_ in items])}'; beat = f', beat {x["beats"][0]}' if x['beats'] else ''; of = f' of {" and ".join(names)}' if names else ''; of += f' on {"the rest" if note == "rest" else note}' if note else ''
        told.append(f'{bars}{beat}: ' + ('the fermatas are taken as they were read' if x['has'] is None else f'a fermata{of}: all voices slow down there' if x['has'] else f'no fermata{of}'))
        if x['has'] is not None:
            later.append((len(told) - 1, items))
    for i, items in later:          # when all is laid down: what else is said of a bar can change where it is slow
        if not items[0][2]['has']:
            left = [(n, _still(systems[at[n][0]], at[n][1], (out.get('fermatas') or {}).get(slot) or [], at[n][3])) for n, slot, _ in items]; none = [n for n, t in left if not t]; many = len(items) > 1
            told[i] += '. ' + '. '.join([*([f'The files do not slow down for a fermata in {f"bar{"s" * (len(none) > 1)} {breves.listed(none)}" if many else "this bar"}'] if none else []), *((f'Bar {n}: ' if many else '') + t for n, t in left if t)])
            continue
        said_ = [(n, _done(systems[at[n][0]], at[n][1], n, item, have_, at[n][3])) for n, slot, item in items for have_ in [(out.get('fermatas') or {}).get(slot) or []]]
        told[i] += '. ' + ' '.join((f'Bar {n}: ' if len(items) > 1 else '') + t + '.' for n, t in said_)[:-1]
    return told, bad


def _words(xs):
    """what was said of a bar, in words"""
    if xs is None:
        return 'as read'
    one = lambda x: ('a fermata' if x['has'] else 'no fermata') + (f' of {" and ".join(x["voices"])}' if x.get('voices') else '') + (f' on beat {quarters(F(x["onset"]) + 1)}' if 'onset' in x else '') + (f' ({x["note"]})' if x.get('note') else '')
    return ', '.join(map(one, xs))


def changed(before, after, systems):
    """what an answer changes, for the reply (was_is.py)"""
    a, b = (x.get('fermatas') or {} for x in (before, after)); by = {}
    for n, k in enumerate(playing_order.slots(systems), 1):
        if a.get(k) != b.get(k):
            by.setdefault((_words(a.get(k)), _words(b.get(k))), []).append(n)
    return [f'bar{"s" * (len(ns) > 1)} {breves.listed(ns)}, fermatas: {x} -> {y}' for (x, y), ns in by.items()]


def reported(systems, voices, said):
    """the lines of report.md: every fermata the files are held at, and those that are not used"""
    held, out = [], []; at = _rows(systems, voices)
    for n, (si, c, slot, who) in at.items():
        s = systems[si]; given = (said or {}).get(slot); here = sorted({(F(e['onset']), k) for k, e in holding(s, c)})
        if here:
            es = [e for _, e in holding(s, c)]; some = len(_spans(es)) < len({(F(e['onset']), F(e['onset']) + F(e['dur'])) for e in es})          # not from every one of them
            held.append(f'- bar {n} (page {s["page"]}): {_on(here, who)}' + (f'. {_slow_words(slow(s, c), s["lengths"][c])}' if some else '') + (' (with your answer)' if given else ''))
        elif given:
            out.append(f'- bar {n} (page {s["page"]}): none, by your answer')
        out += [f'- bar {n} (page {s["page"]}): your answer names beat {quarters(F(x["onset"]) + 1)}, and no {"note or rest" if not x.get("note") else x["note"]} begins there now. It does nothing: please say it again'
                for x in given or [] if x['has'] and not _there(s, c, F(x['onset']), x.get('staves'), x.get('note'))]
    left = _left(systems, voices, said)
    L = ['', '## Fermatas', '', 'The files slow down at these. Where one is wrong, "bar N has no fermata" takes it away; where one is missing, "bar N has a fermata on beat M" puts it there.', '', *held] if held else []
    L += ([] if L else ['', '## Fermatas', '']) + ['', *out] if out else []
    if left:
        L += ['', '## Fermatas read by one program only and not used', '', 'More often than not another sign stands there, so the files do not slow down. ' + HOW, '', *(f'- bar {n} (page {page}): {where}' for n, _, page, where in left)]
    return L
