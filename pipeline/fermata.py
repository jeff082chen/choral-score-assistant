"""The fermatas of a bar that one engine alone read, and what the user says about fermatas.

A fermata slows every voice. Where all the fermatas of a bar, on all its staves, were read by Audiveris alone (homr read none at these moments and the image
shows none by its shape), more of them are other signs than fermatas: such a bar is not held, and is put to the user (rules: fermata-alone, fermata-alone-told).
fuse.py writes them down in the system: "fermatas_left": [{"col", "staff", "onset"}].

An answer about a bar is kept by its place in answers.json, what was said of it in this order:

  "fermatas": {"p2.s1.b0": [{"has": false}, {"has": true, "onset": "2", "staves": [0], "voices": ["S"]}]}

without "onset": the whole bar; without "staves": every staff. fuse.py carries it out last (rules: fermata-answered)."""
import re
from fractions import Fraction as F
import bars as BAR
import breves, playing_order, rules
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
                    left += [dict(col=c, staff=k, onset=str(on)) for on in sorted(x)]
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
    later = any(F(e['onset']) > 0 for _, e in at) and not any(F(e['onset']) == 0 and not whole(e) for _, e in at)
    return [(k, e) for k, e in at if not (later and whole(e))] if rules.on('fermata-whole-rest') else at


def _begins(s, c, on, staves=None):
    """the staves of a system on which a note or a rest begins at that moment of a bar"""
    return [k for k, st in enumerate(s['staves']) if (staves is None or k in staves) and any(F(e['onset']) == on for e in BAR.adopted(st['bars'][c]) or [])]


def answered(systems, said):
    """what the user said of the fermatas (answers.json "fermatas") -> how many bars"""
    n = 0
    for s in systems:
        for c in range(s['ncol']):
            given = (said or {}).get(f'p{s["page"]}.s{s["system"]}.b{c}') or []; n += bool(given)
            for x in given:
                on = F(x['onset']) if 'onset' in x else None
                for k in _begins(s, c, on, x.get('staves')) if x['has'] else x.get('staves', range(len(s['staves']))):
                    b = s['staves'][k]['bars'][c]
                    if x['has']:
                        b['events'] = [dict(e, fermata='said' if e.get('whole_rest') else True) if F(e['onset']) == on else e for e in BAR.adopted(b)]
                    else:
                        _clear(b, on)
    return n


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
_WHO = r'(?:[\s,，的]*(?P<who>' + playing_order._VOICES + r'))?'
_SAID = [re.compile(r'(?<![A-Za-z])' + _BARS + _BEAT.format(1) + _WHO + r'\s*(?:(?i:ha(?:s|ve))\s+(?:(?P<no>(?i:no))\s+|(?i:an?\s+)?)(?i:fermatas?)(?![A-Za-z])|(?P<none>沒有|沒)?有?\s*(?:延長記號|延長符號))' + _BEAT.format(2)),
         re.compile(r'(?<![A-Za-z])' + _BARS + r'\s*(?P<back>(?i:fermatas?\s+as\s+read)(?![A-Za-z])|的?\s*(?:延長記號|延長符號)\s*照讀到的)')]


def take(said):
    """what the user wrote about fermatas, to be laid down when who sings which staff is known (put):
        bar 12 has no fermata                  (第 12 小節沒有延長記號); bars 12-13, 20 have no fermata
        bar 12 beat 3 has a fermata            (第 12 小節第 3 拍有延長記號); also: bar 12 has a fermata on beat 3
        bar 12 beat 3 S has a fermata          (第 12 小節第 3 拍 S 有延長記號)
        bar 12 fermatas as read                (第 12 小節的延長記號照讀到的): takes back what was said of the bar
    -> ([what is asked for], the answer without it)"""
    out = []

    def one(m):
        g = m.groupdict(); ns = []
        for a, b in re.findall(r'(\d+)(?:\s*(?:-|–|to|到|至)\s*(\d+))?', g['bars'] or g['zh']):
            ns += range(int(a), int(b or a) + 1) if int(b or a) >= int(a) else [0]
        beats = [g[k] for k in ('beat1', 'zhbeat1', 'beat2', 'zhbeat2') if g.get(k)]
        out.append(dict(text=' '.join(m.group(0).split()), bars=ns, beats=beats, who=g.get('who'), has=None if g.get('back') else not (g.get('no') or g.get('none')))); return ' '
    for p in reversed(_SAID):
        said = p.sub(one, said)
    return out, said


def put(asks, systems, voices, out, name):
    """lays what take found into the answers. voices: who is on each staff with this answer; name: a voice's name as the program has it (answer.staff_name)
    -> ([understood], [what could not be placed])"""
    if not asks:
        return [], []
    told, bad = [], []; at = _rows(systems, voices); slots = playing_order.slots(systems)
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
            ks = sorted({k for v in names for k, w in enumerate(who) if v in w.split('+')}); lost = [v for v in names if not any(v in w.split('+') for w in who)]
            if lost:
                why = f'bar {n}: no staff holds {", ".join(lost)} there. The staves are, from the top: {", ".join(who)}'
            elif F((out.get('lengths') or {}).get(slot) or L) != L:
                why = f'bar {n}: this answer gives the bar another length, and what is read in it can be another then. Say the length of the bar first, and the fermata in the next answer'
            elif x['has'] and on is None:
                why = f'please say on which beat, as "bar {n} has a fermata on beat M". Notes and rests begin there on beat {begin}'
            elif on is not None and not _begins(s, c, on, ks or None):
                why = f'bar {n}: no note or rest{" of " + " and ".join(names) if names else ""} begins on beat {x["beats"][0]}. In this bar they begin on beat {begin}'
            elif x['has'] is None and slot not in (out.get('fermatas') or {}):
                why = f'bar {n}: nothing was said of its fermatas before, so there is nothing to take back'
            if why:
                break
            item.update({'onset': str(on)} if on is not None else {}, **(dict(staves=ks, voices=names) if names else {})); items.append((n, slot, item))
        if why:
            bad.append(f'{what}: {why}'); continue
        have = out.setdefault('fermatas', {})
        for n, slot, item in items:
            if x['has'] is None:
                del have[slot]
            elif item == dict(has=False):
                have[slot] = [item]
            else:
                have[slot] = [y for y in have.get(slot) or [] if {**y, 'has': 0} != {**item, 'has': 0}] + [item]
        if not have:
            del out['fermatas']
        bars = f'bar{"s" * (len(items) > 1)} {breves.listed([n for n, *_ in items])}'; beat = f', beat {x["beats"][0]}' if x['beats'] else ''; of = f' of {" and ".join(names)}' if x['who'] else ''
        told.append(f'{bars}{beat}: ' + ('the fermatas are taken as they were read' if x['has'] is None else f'a fermata{of}: all voices slow down there' if x['has'] else f'no fermata{of}'))
    return told, bad


def _words(xs):
    """what was said of a bar, in words"""
    if xs is None:
        return 'as read'
    one = lambda x: ('a fermata' if x['has'] else 'no fermata') + (f' of {" and ".join(x["voices"])}' if x.get('voices') else '') + (f' on beat {quarters(F(x["onset"]) + 1)}' if 'onset' in x else '')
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
            held.append(f'- bar {n} (page {s["page"]}): {_on(here, who)}' + (' (with your answer)' if given else ''))
        elif given:
            out.append(f'- bar {n} (page {s["page"]}): none, by your answer')
        out += [f'- bar {n} (page {s["page"]}): your answer names beat {quarters(F(x["onset"]) + 1)}, and no note or rest begins there now. It does nothing: please say it again'
                for x in given or [] if x['has'] and not _begins(s, c, F(x['onset']), x.get('staves'))]
    left = _left(systems, voices, said)
    L = ['', '## Fermatas', '', 'The files slow down at these. Where one is wrong, "bar N has no fermata" takes it away; where one is missing, "bar N has a fermata on beat M" puts it there.', '', *held] if held else []
    L += ([] if L else ['', '## Fermatas', '']) + ['', *out] if out else []
    if left:
        L += ['', '## Fermatas read by one program only and not used', '', 'More often than not another sign stands there, so the files do not slow down. ' + HOW, '', *(f'- bar {n} (page {page}): {where}' for n, _, page, where in left)]
    return L
