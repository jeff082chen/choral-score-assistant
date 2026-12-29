#!/usr/bin/env python3
"""What the run is not sure of about voices and instruments, put to the user before the long steps.

usage: questions.py JOB.json [--out OUT_DIR]
needs: work/fused.json, work/voices.json
writes: OUT/questions.md, OUT/questions/qN.png (the system each question is about), work/questions.json
exit code 0: nothing to ask; 3: there are questions.

A question is raised where the evidence on the page does not settle who plays a staff:
  names     no staff names are printed and the voices were named by clef and position
  layout    a system whose staves could not be matched to the voices by printed names (flagged by voices.py)
  no words  a voice staff with notes but no words while other voices have words (cross noteheads: spoken or
            percussive lines carry no pitch; or an instrument that was taken for a voice); not for a voice that
            has words in a good part of its other systems (a held vowel, a vocalise)
  octave    a treble clef that may have an 8 under it, on staves that sound as written (rules: octave-clef-ask)
The answers go into answers.json next to JOB.json (voices.py and export.py read it):
  {"order":    {"times": [...], "jumps": [...], "endings": [...]}, how often repeats are played, D.S. / D.C., first endings (playing_order.py)
   "systems":  {"p3.s1": {"staves": ["S", "A", null, "piano", "piano"],    who is on each staff of a system, top to bottom: voices ("S", "S+A",
                                                                   "Tenor Solo"), "piano", "instrument", "skip" (no music to be played: role_of); null: as read
                          "blank": [2],                            the staves the user left open when naming the others (answer.py): told in the report, and
                                                                   where the system then contradicts itself the run stops once (clashes)
                          "every": "v:S v:A v:T k: k:",            said of every system read like this one: asked about where another one turns up
                          "changes": [{"staff": 0, "from": "b2@3/2", "to": "b4", "voices": "S Solo"}]}},   from a moment of a bar to the end of a bar ("to"
                                                                   left out: of the system). Places are counted from 0; whether they are still the same: places.py
   "octaves":  {"p3.s1": {"0": -1}},                                a staff on a treble clef that sounds an octave lower (-1) or as written (0), counted from 0
   "unpitched": "T2:9-40,B2:1-8",                                   voices without pitch, with written bars
   "settings": {"lyrics_language": "客語", "hakka_accent": "hailu"},  SETTINGS below; questions.md lists them with their values
   "confirmed": true}                                               the reading is right as it now stands: run.py goes on
An answered question is not asked again. An entry in another form is not used, and the run stops once to say so (answer_form.py).
"""
import argparse, glob, collections, json, os, re, sys, textwrap
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lexicon, omr, rules, system_cuts
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import answer_form, breves, fermata, free_repeats, leave_out, names_over, places, playing_order, staff_hints, tempos  # noqa: E402
from said import NAME_HERE, stand_in  # noqa: E402

# What the user can set besides voices and notation, in their answer (answer.py) or under "settings" in answers.json.
# values: the choices (None: free text); default: what holds when nothing is said; shown: how the default reads.
SETTINGS = collections.OrderedDict(
    lyrics_language=dict(about='the language of the lyrics, when the program is not to decide it itself ("auto": it decides again)', values=None, default='',
                         shown='decided from the words (Taiwanese and Hakka are told apart by the dictionary words in the text)'),
    hakka_accent=dict(about='the accent Hakka lyrics are romanised in: ' + ', '.join(f'{k} {v}' for k, v in lexicon.ACCENT_NAMES.items()),
                      values=list(lexicon.ACCENTS), default='sixian'),
    romanise=dict(about='romanisation printed under lyrics in Han characters. auto: where the score prints none and a dictionary '
                        'of the language is installed; on: where the score prints none, by the local model if there is no '
                        'dictionary; off: never. A romanisation printed in the score is always left as it is',
                  values=['auto', 'on', 'off'], default='auto'),
    note_names=dict(about='note names printed on the pages: letter (C D E), fixed do, movable do, jianpu (numbers), none',
                    values=['letter', 'fixed', 'movable', 'jianpu', 'none'], default='letter'),
    tempo=dict(about='quarter notes a minute at the beginning of the practice audio, up to the next tempo number read in the score (a number)', values=None, default='',
               shown='as printed in the score'))


def setting(answers, name):
    return ((answers or {}).get('settings') or {}).get(name) or SETTINGS[name]['default']


def take_settings(answers, new):
    """lay the settings named in new over those in answers; a value that is not one of the choices is dropped -> those dropped"""
    bad = []
    for k, v in (new or {}).items():
        v = str(v or '').strip()
        if k not in SETTINGS or not v:
            continue
        vals = SETTINGS[k]['values']
        if k == 'tempo':
            try:
                v = str(float(v)) if tempos.LEAST <= float(v) <= tempos.MOST else ''
            except ValueError:
                v = ''
        if not v or vals and v not in vals:
            bad.append(f'{k}: {v}'); continue
        if v in ('default', 'auto', SETTINGS[k]['default']) and (k != 'romanise' or v != 'on'):
            (answers.get('settings') or {}).pop(k, None)
        else:
            answers.setdefault('settings', {})[k] = v
    return bad


def layout_key(row):
    return ' '.join((x['role'][0] + ':' + '+'.join(x['voices'])) if x['voices'] else x['role'][0] + ':' for x in row)


def layout_staves(key):
    """layout_key back into its staves, top to bottom: 'v:S Solo v:S+A k:' -> ['v:S Solo', 'v:S+A', 'k:'] (a name may have a space in it)"""
    return re.split(r' (?=[a-z]:)', key) if key else []


def load_answers(job_path):
    """the user's answers in the forms the program reads (answer_form.py)"""
    return read_answers(job_path)[0]


def read_answers(job_path):
    """-> (the user's answers, the entries of answers.json that are in no form the program reads: answer_form.split)"""
    p = os.path.join(os.path.dirname(os.path.abspath(job_path)), 'answers.json')
    return answer_form.split(json.load(open(p)) if os.path.exists(p) else {})


def answers_in_force(job_path, work):
    """the user's answers whose place in the score is still the same (places.py): what the steps after the fusion go by"""
    return places.in_force(load_answers(job_path), work)[0]


def solo_as_printed(name):
    """'S-solo', 'S solo', 'S soloist' -> 'S Solo': one name for the solo of a voice, however an answer writes it"""
    return re.sub(r'(?i)(?<=[\w.\'])(?:-|\s+)solo(?:ist)?\b(?=\s*\d*\s*(?:\+|$))', ' Solo', name)


def role_of(text):
    """what an answer calls one staff -> its role. Voices by their names ("S", "S+A" for two on one staff, "Tenor
    Solo"); "piano"; "instrument" or "instrument:double bass"; "skip" for a staff that is no music to be played (an
    ossia, a table of ranges): it is silent, and a system of such staves only is left out of the piece."""
    t = text.strip(); low = t.lower()
    if low in ('piano', 'keyboard'):
        return dict(role='keyboard', voices=[])
    if low in ('skip', 'not music'):
        return dict(role='skip', voices=[])
    if low in ('instrument', '-') or low.startswith('instrument:'):
        return dict(role='instrument', voices=[])
    return dict(role='voice', voices=[solo_as_printed(v.strip()) for v in t.split('+') if v.strip()])


def now_named(x):
    """what a staff is taken for, as an answer would name it (role_of)"""
    return {'keyboard': 'piano'}.get(x['role'], '+'.join(x['voices']) or x['role'])


def left_blank(answers, voices):
    """-> [(system, its number on the page, [the staves (from 0) the user named nothing for when naming the others])]"""
    given = answers.get('systems') or {}
    if not any(g.get('blank') for g in given.values()):
        return []
    return [(si, n, given[places.slot(v)]['blank']) for si, (v, n) in enumerate(zip(voices['systems'], numbers_down(voices['systems'])))
            if (given.get(places.slot(v)) or {}).get('blank')]


def by_place(told):
    """[(page, system number, text)] -> one line for each text, with every place it holds for"""
    out = collections.OrderedDict()
    for p, n, text in told:
        out.setdefault(text, []).append(f'page {p} system {n}')
    return [f'{", ".join(at)}: {text}' for text, at in out.items()]


def blanks_said(answers, voices):
    """the staves left open in an answer, each with what it is taken for: for the report"""
    return by_place([(v['page'], n, f'staff {k + 1} was not named in your answer, it stays as it was taken: {now_named(v["staves"][k])}')
                     for si, n, ks in left_blank(answers, voices) for v in [voices['systems'][si]] for k in ks])


def clashes(answers, voices, stood=False):
    """the systems of which the user named some staves and which, with the others as they were taken, contradict themselves: a
    voice on two staves, or a voice of the piece on none -> [what the user is told]. Only what came with the answers; stood: instead
    what was there before any answer, which is what the question was about (a system of fewer staves than voices, say)"""
    read = [[x[2:].split('+') if x.startswith('v:') else [] for x in layout_staves(v.get('layout_read') or '')] for v in voices['systems']]
    found = list(dict.fromkeys(n for r in read for x in r for n in x if n)); given = (answers.get('systems') or {}).values()
    brought = {n for g in given for t in [*(g.get('staves') or []), *(c['voices'] for c in g.get('changes') or [])] if t for n in role_of(t)['voices']} - set(found)
    listed = list(dict.fromkeys([*voices['voices'], *found, *(n for v in voices['systems'] for x in v['staves'] for n in x['voices'])]))
    plain = lambda v: v.rstrip('0123456789')
    same = lambda a, b: a == b or plain(a) == plain(b) and plain(a) in (a, b)          # S has a staff where S1 has one, and S1 where S has

    def wrong(rows, more, names):
        at = collections.OrderedDict()
        for k, row in enumerate(rows):
            for name in dict.fromkeys(row):
                at.setdefault(name, []).append(k)
        return {n: on for n, on in at.items() if len(on) > 1}, [n for n in names if not any(same(n, x) for x in [*at, *more])]
    told = []
    for si, n, ks in left_blank(answers, voices):
        v = voices['systems'][si]; row = v['staves']
        two, none = wrong([x['voices'] for x in row], [name for x in row for c in x.get('changes') or [] for name in c['voices']], listed)
        two0, none0 = wrong(read[si], [], [x for x in listed if x not in brought]) if read[si] else ({}, [])
        two = {x: on for x, on in two.items() if (set(on) <= set(two0.get(x, ()))) == stood}; none = [x for x in none if (x in none0) == stood]
        if two or none:
            told.append((v['page'], n, '; '.join([f'{x} is on staves {" and ".join(str(k + 1) for k in on)}' for x, on in two.items()]
                                                 + [f'{", ".join(none)} of the voices of the piece {"has" if len(none) == 1 else "have"} no staff'] * bool(none))
                         + f'. Taken as: {", ".join(f"{k + 1} {now_named(x)}" + " (not named in your answer)" * (k in ks) for k, x in enumerate(row))}'))
    return by_place(told)


def apply_answers(rows, systems, answers):
    """the user's assignments replace the ones found (those in force: places.in_force); -> number of staves changed"""
    n = 0
    for s, row in zip(systems, rows):
        given = (answers.get('systems') or {}).get(places.slot(s)) or {}
        for x, t in zip(row, given.get('staves') or []):
            if t:
                x.update(role_of(t), answered=True); n += 1
        for k, x in enumerate(row):
            made = changes_of([c for c in given.get('changes') or [] if c['staff'] == k], x, s['ncol'])
            if made:
                x.update(changes=made, answered=True); n += 1
        # bars in which the notes of a divided voice go to its lines the other way round (the lines cross)
        for slot, vs_ in (answers.get('swaps') or {}).items():
            head, col, onset = place(slot)
            if head == f'p{s["page"]}.s{s["system"]}':
                for x in row:
                    x.setdefault('swaps', []).extend(dict(col=col, onset=str(onset), voice=v) for v in vs_)
        # notes written by hand: added to a note of a staff, put in its place, taken away, or put in at a beat
        for slot, edits in (answers.get('notes') or {}).items():
            head, col, onset = place(slot)
            if head == f'p{s["page"]}.s{s["system"]}':
                for e in edits:
                    if e['staff'] < len(row):
                        row[e['staff']].setdefault('edits', []).append(dict(e, col=col, onset=str(onset))); n += 1
    return n


def changes_of(said, role, ncol):
    """what the answers about parts of a system make of one staff: [dict(col, onset, role, voices)], each from its moment on (role_at).
    Where two of them speak of the same moment the one that begins later holds; where one ends, what held around it does"""
    from fractions import Fraction
    end = (ncol, Fraction(0))
    spans = sorted(((*place('.' + c['from'])[1:],), (place('.' + c['to'])[1] + 1, Fraction(0)) if c.get('to') else end, c['voices']) for c in said)
    out, now = [], None
    for at in sorted({t for a, b, _ in spans for t in (a, b)} - {end}):
        k = max((i for i, (a, b, _) in enumerate(spans) if a <= at < b), default=None)
        if k != now:
            new = role_of(spans[k][2]) if k is not None else dict(role=role['role'], voices=list(role['voices']))
            out.append(dict(col=at[0], onset=str(at[1]), **new)); now = k
    return out


def place(slot):
    """'p3.s0.b2@3/2' -> ('p3.s0', 2, Fraction(3, 2)): a system, a bar of it, a moment of the bar (0 when none is given)"""
    from fractions import Fraction
    head, _, rest = slot.rpartition('.b')
    col, _, onset = rest.partition('@')
    return head, int(col), Fraction(onset or 0)


def role_at(role, col, onset=0):
    """what a staff is at a moment of bar `col` of its system: as the system says, or as the last change before it"""
    from fractions import Fraction
    for ch in reversed(role.get('changes') or []):
        if (ch['col'], Fraction(ch.get('onset') or 0)) <= (col, Fraction(onset)):
            return ch
    return role


def swapped(role, col, onset, voice):
    """whether the lines of `voice` cross at this moment of bar `col` (the user said so)"""
    from fractions import Fraction
    return any(sw['col'] == col and sw['voice'] == voice and Fraction(sw['onset']) <= Fraction(onset) for sw in role.get('swaps') or [])


def first_bars(fused):
    """-> per system, the number of its first bar, counted from 1 at the first bar of the piece"""
    out, n = [], 1
    for s in fused['systems']:
        out.append(n); n += sum(sum(playing_order.put_in(s, c)[:2]) + 1 for c in range(s['ncol']))
    return out


def layout_ids(voices):
    """-> ({layout as it now reads: 'L1', ...} in order of appearance, {page: [(number on the page, system index, id)]}):
    short names for the layouts, and where each system is, for the user and the model to speak of them"""
    ids = collections.OrderedDict(); pages = collections.OrderedDict()
    for si, v in enumerate(voices['systems']):
        i = ids.setdefault(layout_key(v['staves']), f'L{len(ids) + 1}')
        pages.setdefault(v['page'], []).append((len(pages.get(v['page'], [])) + 1, si, i))
    return ids, pages


def image_tops(work):
    """the staves the image detector found (work/staves.json), page by page: {page: [the top line of each, counted
    from 0 down the page]}, which is how answers.json "joins" names them"""
    p = os.path.join(work, 'staves.json')
    return {int(k): [st['lines'][0] for st in v] for k, v in json.load(open(p)).items()} if os.path.exists(p) else {}


def staves_joined(upper, lower, tops):
    """two systems of a page made one, as answers.json "joins" keeps it: "pP.stA-B", A the first staff of upper and B
    the last of lower that the image detector found (tops: image_tops) -> that, or None where neither has one"""
    k = [tops.get(upper['page'], []).index(st['top']) for s in (upper, lower) for st in s['staves']
         if st.get('top') in tops.get(upper['page'], [])]
    return f'p{upper["page"]}.st{k[0]}-{k[-1]}' if k else None


# the notes a metronome mark may count, in quarters: for the question where the note was not made out


def find(fused, voices, answers, tops=None):
    qs = []; systems = fused['systems']; vs = voices['systems']
    answered = lambda si: any(x.get('answered') for x in vs[si]['staves'])
    asked = {}; seen = set()          # seen: (what is asked, system)
    for f in voices.get('flags', []):
        si = f.get('system')
        if si is None or answered(si):
            continue
        layout = layout_key(vs[si]['staves']); key = (layout, f['note'] if f.get('told') else None)       # what a rule did is asked by itself: another note about the layout does not hide it
        if key in asked:            # one question for a layout, however many systems have it
            asked[key]['systems'] += (key, si) not in seen; seen.add((key, si))          # a system may have two notes: names set aside, and none printed
            continue
        seen.add((key, si))
        asked[key] = dict(kind='layout' if f.get('uncertain') else 'names', system=si, page=f['page'], note=f['note'],
                          layout=layout, systems=1, asked_for=why_asked(f))
        if asked[key]['asked_for'] in TAKEN:
            ev = (vs[si].get('evidence') or {}).get('staves') or []
            asked[key]['rows'] = [dict(clef=(ev[k] if k < len(ev) else {}).get('clef'), label=' '.join(((ev[k] if k < len(ev) else {}).get('label') or '').split()),
                                       taken=now_named(x)) for k, x in enumerate(vs[si]['staves'])]
            number = numbers_down(vs); mine = [i for i, v in enumerate(vs) if layout_key(v['staves']) == layout]
            asked[key]['at'] = [[vs[i]['page'], number[i]] for i in mine]; asked[key]['hints'] = staff_hints.hints(vs, number, mine)
        qs.append(asked[key])
    for q in qs:
        q['note'] += f' (the same in {q["systems"]} systems)' if q['systems'] > 1 else ''
    # What the user said of every system read like one, and a system read like it that was not there then: the answer is kept by
    # the places of the systems and does not reach it. It is asked about, with that answer to copy
    given = answers.get('systems') or {}; new = collections.OrderedDict(); number = numbers_down(systems)
    for si, s in enumerate(systems):
        like = next((g for g in given.values() if g.get('every') and g['every'] == vs[si].get('layout_read')), None)
        if like and places.slot(s) not in given:
            new.setdefault(like['every'], (like, []))[1].append(si)
    ids = layout_ids(voices)[0] if new else {}
    for like, at in new.values():
        names = ', '.join(x or '?' for x in like['staves'])
        there = f'You said of the systems read like this one: {names}. {"This one was" if len(at) == 1 else "These were"} not among them then, and that answer is not used here.'
        lines = [f'{ids[layout_key(vs[si]["staves"])]} p{systems[si]["page"]} s{number[si]}: {names}' for si in at]
        qs.append(dict(kind='layout', system=at[0], page=systems[at[0]]['page'], layout=layout_key(vs[at[0]]['staves']), systems=len(at),
                       note=f'{there} If it holds here too, answer ' + '; '.join(f'"{x}"' for x in lines),
                       parts=playing_order.parts(f'Does your answer hold {"for this system" if len(at) == 1 else "for these systems"} too?', [there], lines,
                                                 [f'If it holds here too, {"this is the line" if len(at) == 1 else "these are the lines"}.'], whole=True)))
    # a voice the user has spoken about (answer.py: sung, imitating an instrument, without pitch) is not asked about
    unp = {i.partition(':')[0] for i in (answers.get('unpitched') or '').split(',') if i} | {n for n, v in (answers.get('voices') or {}).items() if v.get('kind') != 'as read'}
    # A voice that has words under it in a good part of its systems sings: a stretch without words is then a held
    # vowel or a vocalise ("Ah" with a line after it, humming), not a line without pitch or an instrument.
    sung = collections.Counter(); busy = collections.Counter()
    firsts = first_bars(dict(systems=systems + [dict(ncol=0)]))
    for si, s in enumerate(systems):
        ev = (vs[si].get('evidence') or {}).get('staves') or []
        for k, x in enumerate(s['staves']):
            role = vs[si]['staves'][k]
            if role['role'] == 'voice' and len(role['voices']) == 1 and k < len(ev) \
                    and sum(not e['rest'] for b in x['bars'] for e in BAR.adopted(b) or []) >= 4:
                busy[role['voices'][0]] += 1; sung[role['voices'][0]] += ev[k].get('lyrics', 0) >= 2
    sings = {v for v in busy if sung[v] >= 2 and sung[v] * 4 >= busy[v]}
    spans = collections.defaultdict(list); bar0 = 0
    for si, s in enumerate(systems):
        ev = (vs[si].get('evidence') or {}).get('staves') or []
        bar0, ends = firsts[si] - 1, firsts[si + 1] - 1
        worded = any(e.get('lyrics', 0) >= 2 for e in ev)
        for k, x in enumerate(s['staves']):
            role = vs[si]['staves'][k]
            if (role['role'] == 'voice' and len(role['voices']) == 1 and worded and k < len(ev) and not ev[k].get('lyrics')
                    and not role.get('answered') and role['voices'][0] not in unp and role['voices'][0] not in sings
                    and (n := sum(not e['rest'] for b in x['bars'] for e in BAR.adopted(b) or [])) >= 4
                    # nor where the noteheads are crosses: the image has settled that the line has no pitch (fuse.py)
                    and not all(b.get('unpitched') for b in x['bars'] if any(not e['rest'] for e in BAR.adopted(b) or []))
                    # nor a row of letter-sized marks under it (words in a script the text reading does not know)
                    and ev[k].get('ink', 0) < max(3, n / 2)):
                r = spans[role['voices'][0]]
                if r and r[-1][1] == bar0:
                    r[-1][1] = ends
                else:
                    r.append([bar0, ends, si, k])
    for v, r in spans.items():
        qs.append(dict(kind='no words', voice=v, system=r[0][2], page=systems[r[0][2]]['page'], staff=r[0][3], number=numbers_down(systems)[r[0][2]],
                       bars=[[a + 1, b] for a, b, _, _ in r],
                       note=f'{v} has notes but no words in bars {", ".join(f"{a + 1}-{b}" for a, b, _, _ in r)}'))
    # A system of one staff right under another system of its page, in a piece whose systems have more staves: the
    # line down the left edge that joins the staves of a system may not have been seen there (pale print, the lower
    # staff of a keyboard under its brace). The picture shows it; an answer puts the two together.
    several = any(len(s['staves']) > 1 for s in systems); usual, filled = put_together(systems)
    for si, s in enumerate(systems):
        if (several and si and len(s['staves']) == 1 and systems[si - 1]['page'] == s['page']
                and not s.get('joined_by_hand') and not answered(si)):
            k = sum(1 for x in systems[:si + 1] if x['page'] == s['page'])        # counted from 1 down the page
            qs.append(dict(kind='one staff', system=si, page=s['page'], above=True, count=(k - 1, k), usual=usual, fills=si in filled,
                           note=f'System {k} of page {s["page"]} is one staff alone, right under system {k - 1}'))
            if tops is not None:        # what answers.json "joins" keeps when the answer says they are one
                qs[-1]['joins'] = staves_joined(systems[si - 1], s, tops)
    # pages whose systems may be cut wrong (voices.cut_pages); not where the user has put systems together or has said what every system is
    for x in voices.get('cut_pages') or []:
        on = [si for si, s in enumerate(systems) if s['page'] == x['page']]
        if any(systems[si].get('joined_by_hand') for si in on) or all(answered(si) for si in on):
            continue
        qs.append(dict(kind='systems', rule='system-cut-doubt', system=on[0], page=x['page'], whole=True, pairs=x['pairs'],
                       note=f'The systems of page {x["page"]} may be cut wrong. No line that joins the staves was found at the left end between '
                            + ', '.join(f'system {a} and system {b}' for a, b in x['pairs']) + f', and the systems of this page have {", ".join(str(len(systems[si]["staves"])) for si in on)} staves, top to bottom'))
    usual = system_cuts.usual(systems)
    for q in qs:
        if q['kind'] in ('layout', 'names') and usual > 1 and system_cuts.many(systems[q['system']], usual):          # not where most systems are one staff: every piano would be two
            q['two'] = [systems[q['system']]['page'], number[q['system']]]
    qs += eights(systems, voices)
    for x in fused.get('set_aside') or []:
        qs.append(dict(kind='set aside', page=x['page'], slot=slot_of(x), aside=x,
                       note=f'{said_aside(x)}. Is it music of the piece?'))
    # No tempo number was read over the first system: the practice files begin at the default tempo. The score may
    # print none there (a word alone, or nothing), or the number was missed: the picture shows which.
    first = (systems[0]['page'], systems[0]['system']) if systems else None
    numbers = [t for t in voices.get('tempos') or [] if isinstance(t[3], (int, float))]
    if systems and not (answers.get('settings') or {}).get('tempo') and not any((t[0], t[1]) == first for t in numbers):
        term = ((voices.get('systems') or [{}])[0].get('evidence') or {}).get('tempo_term')
        there = 'No tempo number was read at the beginning: the files begin at 90 quarter notes a minute' + (f' (the first number read is {numbers[0][3]}, on page {numbers[0][0]}; it holds from there on)' if numbers else '')
        words, case = f'The words "{term}" were read there; they do not change it' if term else '', 'If the score prints a tempo here, or you want another'
        qs.append(dict(kind='tempo', system=0, page=systems[0]['page'], above=True,
                       note=there + (f'. {words}' if words else '') + f'. {case}, answer with the note it counts and the number, as "tempo half = 60"; otherwise no answer is needed.',
                       parts=playing_order.parts('Is a tempo printed at the beginning, or do you want another one?', [f'{there}.', *([f'{words}.'] if words else [])], [tempos.FORM],
                                                 [f'{case}, N is its number. If the number counts another note than a quarter note, write that note in place of "quarter": {tempos.WHICH}. {HEAD}',
                                                  'Where a range is printed, as 60-66, one number of it is enough; the first is a good choice.',
                                                  'It holds up to the next tempo number read in the score.', 'Otherwise no answer is needed.'])))
    # a number was read there, but not the note it counts: the tempo may be half or twice what is printed
    opening = [e for e in ((voices.get('systems') or [{}])[0].get('evidence') or {}).get('tempo') or [] if e['kind'] == 'mark']
    if systems and not (answers.get('settings') or {}).get('tempo') and opening and opening[0].get('unit_unsure'):
        n = opening[0]['printed']; there = f'The tempo number {n} was read at the beginning, but not which note it counts: the files begin at {opening[0]["bpm"]:g} quarter notes a minute.'
        qs.append(dict(kind='tempo', system=0, page=systems[0]['page'], above=True,
                       note=f'{there} If the score prints another note, answer with it: "tempo NOTE = {n}", with one of these for NOTE: {tempos.WHICH}; otherwise no answer is needed.',
                       parts=playing_order.parts('Which note does the printed tempo count?', [there], [f'tempo NOTE = {n}'],
                                                 [f'If the score prints another note, write it in place of NOTE: {tempos.WHICH}. {HEAD}',
                                                  'If it does print a quarter note, you can say so too, with quarter in place of NOTE: the files stay the same, and the report no longer lists this tempo as one whose note was not made out.',
                                                  'Otherwise no answer is needed.'])))
    qs += playing_order.rests_asked(voices, systems, answers.get('rests'))
    qs += breves.asked(systems, answers.get('lengths'))
    qs += fermata.asked(systems, voices, answers.get('fermatas'))
    qs += ends_asked(systems, answers.get('order'))
    qs += endings_asked(systems, answers.get('order'))
    if voices.get('directions'):        # words about how often and in which order the bars are played
        qs += playing_order.only_asked(playing_order.only_open(voices['directions'], systems, voices, repeats_read(systems), answers.get('order')), systems)
        qs += names_over.asked(names_over.open_(voices['directions'], systems, voices), systems, voices)
        qs += playing_order.verses_repeated_asked(playing_order.verses_repeated(voices['directions'], systems, voices, repeats_read(systems), answers.get('order')), systems)
        qs += playing_order.verses_asked(playing_order.verses_open(voices['directions'], systems, voices, repeats_read(systems), answers.get('order')), systems)
        qs += playing_order.asked(voices['directions'], systems, repeats_read(systems), answers.get('order'))
        qs += free_repeats.asked(voices['directions'], systems, repeats_read(systems), answers.get('order'))
        qs += leave_out.asked(voices['directions'], systems, answers.get('order'))
    return qs


def repeat_votes(s, c):
    """whether a repeat starts and whether one ends at bar c of a system: enough of its staves' readings say so"""
    need = BAR.repeat_needed(len(s['staves']))
    return s['repeats'][c][0] >= need, s['repeats'][c][1] >= need


def ends_asked(systems, order):
    """the questions about the ends of repeats that one reading program alone read and the image search found no dots of (rules: repeat-end-unseen)"""
    qs, start, at = [], 0, playing_order.slots(systems); times = (order or {}).get('times') or []; told = {x['to'] for x in times}; begun = {x['from'] for x in times if x['times'] > 1}
    for si, (s, row) in enumerate(zip(systems, playing_order.numbers(systems))):
        for c, n in enumerate(row):
            if at[n - 1] in begun or s.get('repeats') and repeat_votes(s, c)[0]:
                start = n - 1           # where the repeat goes back to (playing_order.goes_back_to)
            if c in (s.get('ends_unseen') or ()) and at[n - 1] not in told:
                where = f'page {s["page"]} system {numbers_down(systems)[si]} bar {c + 1}'
                here = [f'The end of a repeat was read behind bar {n} ({where}) by one of the two reading programs only.',
                        'This program looked for the dots of the sign in the image and did not find them, which does not mean that there are none.',
                        f'Without an answer the repeat is played as it was read: from bar {n} back to bar {start + 1}.']
                case, answer, none = 'if no end of a repeat is printed there', f'repeat {start + 1}-{n} x1', 'If one is printed, no answer is needed.'
                qs.append(dict(kind='playing order', system=si, page=s['page'],
                               note=f'{" ".join(here)} Please look on the page: {case}, answer "{answer}", and it is not played. {none} {playing_order.COUNTED}',
                               parts=playing_order.parts(f'Is the end of a repeat printed behind bar {n}?', here, ['repeat A-B x1'], [f'I{case[1:]}, this is the line, with {start + 1} for A and {n} for B, and it is not played.', none])))
    return qs


def order_bars(systems, said):
    """the bars export.build makes, with what the playing order needs of them. said: playing_order.said_order"""
    import leave_out
    bars = []; blank = lambda: dict(page=s['page'], system=s['system'], repeat_start=False, repeat_end=False, ending=None, ending_starts=[], put_in=True)
    for s in systems:
        for c in range(s['ncol']):
            before, behind, sign = playing_order.put_in(s, c); start, end = repeat_votes(s, c)
            bars += [blank() for _ in range(before)] + [dict(page=s['page'], system=s['system'], repeat_start=start, repeat_end=end, ending=None, ending_starts=(s.get('endings') or [[]] * s['ncol'])[c] or [])] + [blank() for _ in range(behind)]
            if sign > 1 and end:                # the sign of a rest: the repeat ends with its last bar
                bars[len(bars) - behind - 1]['repeat_end'] = False; bars[len(bars) - behind + sign - 2]['repeat_end'] = True
    playing_order.repeats_set(bars, said); playing_order.first_endings(bars, said); leave_out.mark(bars, (), said)
    return bars


def endings_asked(systems, order):
    """the questions about first endings that may begin earlier than taken (rules: ending-start-asked)"""
    if not all(s.get('repeats') for s in systems):
        return []
    said = playing_order.said_order(order, systems)[0]
    return playing_order.endings_asked(order_bars(systems, said), said, systems)


def repeats_read(systems):
    """-> [(first bar, last bar)] of the repeats read, bars counted from 0 through the piece"""
    out, start = [], 0
    for s, c, n in ((s, c, n) for s, row in zip(systems, playing_order.numbers(systems)) for c, n in enumerate(row)):
        i = n - 1
        starts, ends = repeat_votes(s, c) if s.get('repeats') else (False, False)
        start = i if starts else start
        if ends:
            i += max(0, playing_order.put_in(s, c)[2] - 1)        # the sign of a rest: its last bar
            out.append((start, i)); start = i + 1
    return out


def numbers_down(systems):
    """the number of each system on its page as the user counts them, from 1: those of the piece"""
    out, seen = [], collections.Counter()
    for s in systems:
        seen[s['page']] += 1; out.append(seen[s['page']])
    return out


def slot_of(x):
    return f'p{x["page"]}.s{x["system"]}'


def said_aside(x):
    """a system the program left out of the piece (fuse.py, set_aside), in words: for the question and the review list"""
    n = len(x['staves'])
    read = ' | '.join(f'staff {k + 1}: ' * (n > 1) + ' / '.join(st['holds']) for k, st in enumerate(x['staves']))
    return (f'{"One staff" if n == 1 else f"{n} staves"} over part of the line ({slot_of(x)}), left out of the piece: '
            f'{x["ncol"]} bar{"s" * (x["ncol"] != 1)} not in the output and not counted. Read there: {read}')


def percussion_questions(work, systems):
    """what was done with the one-line percussion staves that the user should see: a pattern carried on by a printed
    instruction (the bar number is read from print), bars whose marks did not fill the bar"""
    pp = os.path.join(work, 'percussion.json')
    if not os.path.exists(pp):
        return [], []
    import gm
    d = json.load(open(pp)); qs = []; lines = []
    for i in d['instruments']:
        key = gm.drum(i['name'])
        lines.append(f'- {i["name"]}: {len(i["printed"])} bars printed, {len(i["bars"])} bars played; sounds as '
                     + (gm.DRUMS[key] if key else 'a snare drum (no sound known for this name: "timbres": {"%s": "cowbell"})' % i['name']))
        for c in i['continued']:
            qs.append(dict(kind='percussion', system=c['system'], page=c['page'], above=True,
                           note=f'{i["name"]}: bar {c["from_bar"] + d["first_bar_number"]} is repeated up to bar {c["printed_number"]}'
                                + (f', beat {c["beat"]}' if c['beat'] else ' (not including it)') + f', as printed: "{c["text"]}"'))
    for name, pages in (d.get('second_voice_not_read') or {}).items():
        lines.append(f'- {name}: a second voice written under or over the line on page(s) {", ".join(map(str, pages))} is NOT read')
    for u in d['unsolved']:
        qs.append(dict(kind='percussion', system=u['system'], page=u['page'], above=True,
                       note=f'{u["staff"]}, bar {u["bar"] + d["first_bar_number"]}: left silent, {u["note"]}'))
    return qs, lines


# How often the staves were right when they were taken without an answer, by why the question is asked. Each such question of the
# development scores (001-121 and the 28 others released for it) was compared with the printed page in 2026-12; 3 of the 86
# could not be told from the page. Other staves than the list: 13 right, 32 wrong. Text beside the staves that
# does not fit: 7 right, 9 wrong. Named by position: 18 right, 4 wrong. The user is told the tendency, not the numbers: "in the
# scores checked so far" in the question means this count. Counted again, the numbers here and the two sentences go together.
TAKEN = dict(count='most often wrong', text='wrong about half of the time')


BY_POSITION = 'no staff names printed: assumed '         # how voices.assign begins the note of a reading guessed by position


def eights(systems, voices):
    """the questions about the 8 under a clef (fuse.eights_asked), one for the staves of the same voices"""
    of = collections.OrderedDict(); number = numbers_down(systems)
    for si, (s, v) in enumerate(zip(systems, voices['systems'])):
        for k, st in enumerate(s['staves']):
            if st.get('eight_asked'):
                of.setdefault('+'.join(v['staves'][k]['voices']), []).append((si, k))
    out = []
    for names, at in of.items():
        places_ = [f'page {systems[si]["page"]} system {number[si]} staff {k + 1}' for si, k in at]; one = len(at) == 1; both = all(systems[si]['staves'][k]['eight_asked'] == 'both' for si, k in at)
        there = f'An 8 may be printed under the treble clef of {names}: {", ".join(places_)}. ' + ('Two ways of reading the page see it. ' if both else 'It was seen in the picture only, where another mark can look like it. ') \
            + f'{"This staff sounds" if one else "These staves sound"} as written now'
        out.append(dict(kind='octave', system=at[0][0], page=systems[at[0][0]]['page'], clefs=at, note=there,
                        parts=playing_order.parts(f'Is there an 8 under the clef of {"this staff" if one else "these staves"}?', [f'{there}.', 'With an 8 under the clef a staff sounds an octave lower than written.'], [f'{x} sounds an octave lower' for x in places_],
                                                  [f'If the 8 is there, {"this is the line" if one else "these are the lines; leave out a staff that has none"}.', 'If there is none, no answer is needed.'], whole=True)))
    return out


def why_asked(flag):
    """what a question about the staves of a layout is after: 'guess' where nothing is printed and the staves were named by their
    position; 'told' where a rule decided that no real page has tried yet; 'count' where the staves are not as many as those of the piece's list, 'text' where text beside them does not fit as names: these two
    ask for the names"""
    return 'told' if flag.get('told') else 'count' if flag.get('uncertain') else 'guess' if flag['note'].startswith(BY_POSITION) else 'text'


# for the questions about a tempo: which note is printed
HEAD = 'Whether its head is hollow or filled is best seen in the original: a copy or a scan can fill a hollow one.'


def put_together(systems):
    """which systems belong to one another going by their staves alone -> (the number of staves more than half of the systems of the piece have, those of one
    staff not counted, or None; the systems that together with those before them on the page make up exactly that number). A join offered to be
    copied is one of these: on the scores checked those that ran over the border of two systems were never among them"""
    sizes = [len(s['staves']) for s in systems if len(s['staves']) > 1]; usual = next((n for n in set(sizes) if sizes.count(n) > rules.value('join-line', 'most') * len(sizes)), None); filled, on = set(), []
    for i, s in enumerate(systems) if usual and rules.on('join-line') else ():
        if on and (systems[on[-1]]['page'] != s['page'] or sum(len(systems[k]['staves']) for k in on + [i]) > usual):
            on = []
        on.append(i)
        if sum(len(systems[k]['staves']) for k in on) == usual:
            filled |= set(on[1:]); on = []
    return usual, filled


def shown_note(q):
    """the note of a question as the list shows it: where the names are asked for, what they are taken for is told below, as what happens"""
    return re.sub(r": assumed \[.*\](?=$| \(the same in)", '', q['note']) if q.get('asked_for') in TAKEN else q['note']


def clef_said(clef):
    """a clef as fuse.py holds it, [sign, line, octaves], in words"""
    if not clef:
        return 'no clef read'
    name = {'G2': 'treble clef', 'F4': 'bass clef', 'C3': 'alto clef', 'C4': 'tenor clef'}.get(f'{clef[0]}{clef[1] if len(clef) > 1 else ""}', f'{clef[0]} clef')
    return name + {-1: ' with an 8 below', 1: ' with an 8 above'}.get(clef[2] if len(clef) > 2 else 0, '')


def staves_asked(q, i, n):
    """the parts of a question that asks what each staff of layout i is, n of them. The line to fill in is always empty: a page handed back as it
    was is no answer. Where the hints (staff_hints.py) give names that go together, a line with them is shown to be copied"""
    blank = lambda at, names: f'{i}{at}: ' + ', '.join(f'{k + 1}={names.get(k, "?")}' for k in range(n))
    here, copy, filling = [], [], []
    if q.get('asked_for') in TAKEN:
        rows, at = q['rows'], q['at']
        here += [f'Staff {k}: {clef_said(r["clef"])}, ' + (f'printed beside it: {r["label"]}' if r['label'] else 'nothing read beside it') for k, r in enumerate(rows, 1)]
        if len(at) > 1:
            here += [(f'The {len(at)} systems of this layout need not all be the same. ' if len(at) == q['systems'] else
                      f'{len(at)} systems have this layout; what is said at the top was noticed in {q["systems"]} of them. They need not all be the same. ')
                     + 'They are: ' + '; '.join(f'page {p}: {", ".join(str(m) for x, m in at if x == p)}' for p in dict.fromkeys(p for p, _ in at)) + '.']
        here += staff_hints.lines(q, i)
        here += [f'Without an answer the staves are taken like this: {", ".join(f"{k} {r['taken']}" for k, r in enumerate(rows, 1))}. This says what will happen, it is no suggestion: '
                 f'in the scores checked so far this was {TAKEN[q["asked_for"]]}. A staff you leave open is taken like this too.']
        if (got := staff_hints.names_of(q)) and len(got[1]) == n:         # a staff left "?" is taken as it was: a line that names some of them only would not be right
            copy = [blank(*got)]
        filling += [f'This line holds for every system of layout {i}' + (f'; for one system alone put its page and its number on the page behind "{i}".' if len(at) > 1 else '.')]
    elif 'layout' in q:
        here += [f'Taken as{" (guessed by position, not read from the page)" if q.get("asked_for") == "guess" else ""}: {q["layout"]} (layout {i}).']
        filling += ['If that is right, no answer is needed.']
    return dict(playing_order.parts('What is each staff, top to bottom?', here, [blank('', {})], filling), copy=copy)


def asked_as(q, s, ids):
    """a question in its parts (playing_order.parts); s is the system it is about, ids the short names of the layouts. Every kind of question
    find() and percussion_questions() make that is not only a notice has its parts here, or brings them along"""
    p = playing_order.parts
    if 'parts' in q:
        return q['parts']
    note = f'{shown_note(q)}.'
    if q['kind'] == 'percussion':
        return p('Is this right?', [note], [], ['If this is right, no answer is needed.'])
    if q['kind'] == 'set aside':
        n = len(q['aside']['staves']); names = ', '.join(['S', 'A', 'T', 'B', 'piano', 'piano'][:n]) if n <= 6 else 'S, A, ...'
        return p('Is it music of the piece?', [f'{said_aside(q["aside"])}.'], [f'{q["slot"]}: {", ".join(["?"] * n)}'],
                 [f'If it is (a line sung alone, for example), say what each staff is, top to bottom, such as {names}: it is then part of the piece, and the bars after it are counted anew.',
                  f'If it is not (an ossia, a text in a box), put {", ".join(["skip"] * n)}, or answer nothing: it stays out.'])
    if q['kind'] == 'one staff':
        a, b = q['count']; sure = q['fills']
        here = [f'If it does, the staves of this page add up to systems of {q["usual"]}, the number most systems of this piece have. So this program takes it to belong there, but changes nothing without an answer.' if sure else
                f'Most systems of this piece have {q["usual"]} staves. The systems of this page do not add up to that at this place: the staff may as well begin the next system.' if q['usual'] else
                'The systems of this piece have no usual number of staves to go by.']
        return p(f'Does this staff belong to the system above it?', [note, *here], [f'page {q["page"]} systems A+B are one system'],
                 [f'If it belongs to the system above it (a staff of the same system that was cut off), this is the line, with {a} for A and {b} for B.',
                  'If more staves of this page were cut off, say all of them in one answer, one line for each: a system with a staff still missing is named wrong.',
                  'The staves of the system put together are named anew and shown again: if some of them are the piano, say so then (for example "S, A, T, B, piano, piano" for its layout).',
                  'If it is a system of its own, or begins the next one, no answer is needed here.'])
    if q['kind'] == 'no words':
        spec = ','.join(f'{q["voice"]}:{x}-{y}' for x, y in q['bars'])
        return p('Is this staff sung, spoken or played?', [note, f'It is staff {q["staff"] + 1} of page {s["page"]} system {q["number"]}. The files take it to be sung. Voices that hum, and voices whose words are printed under another staff only, look the same to this program: please look at the page.'],
                 [f'page {s["page"]} system {q["number"]} staff K is an instrument'], [f'If the staff is an instrument, this is the line, with {q["staff"] + 1} for K.', f'If these are cross noteheads (spoken or percussive), say so in your own words, or put "unpitched": "{spec}" in answers.json.',
                  'If it is sung on pitch without words, no answer is needed.'])
    got = staves_asked(q, ids.get(q['layout'], '?'), len(layout_staves(q['layout'])))
    if q.get('two'):
        got = dict(got, filling=[*got['filling'], f'If the picture shows two systems, one under the other, say that first and nothing else about this page: {system_cuts.how(*q["two"])}. The staves are then asked about anew.'])
    return dict(got, here=[note, *got['here']])


# what only informs is not known to be right, so nothing in it can be copied as an answer: how to say it, with letters for the numbers
IN_LETTERS = {'system-cut-doubt': 'Please look which staves belong together on this page. If they are right, there is nothing to do. If two of the systems counted here are one, say so in the form '
                         '"page P systems A+B are one system", with the numbers you see for the letters. If staves are missing or the page is cut off at the left, scanning it again is the surest way.',
              'fermata-alone-told': fermata.HOW,
              'repeat-on-its-own': 'There is nothing to answer.',
              'ossia-read': 'Only where the two versions stand one behind the other, each in bars of its own, and you want one of them: look on the page which bars are the other one, and write "leave out bars A-B", with their numbers for the letters. '
                            'Where the other version stands in the same bars as the notes it can replace (a small staff over or under them, or small notes), do not leave out bars: the notes themselves would go too.'}


def told_apart(x):
    """one line of questions.md in lines a telephone shows, about WIDE letters each; what stands between ` ` is not broken"""
    lead = re.match(r'(- )?', x).group(); held = re.sub(r'`[^`]*`', lambda m: m.group().replace(' ', '\0'), x)
    return [y.replace('\0', ' ') for y in textwrap.wrap(held[len(lead):], WIDE, initial_indent=lead, subsequent_indent=' ' * len(lead), break_long_words=False, break_on_hyphens=False)] or ['']


def shown(q, s, ids):
    """the three blocks of a question, always in this order: what is asked; what was read in this score, with the picture; the line to fill in"""
    p = asked_as(q, s, ids); p['copy'] = [x for x in p['copy'] if not stand_in(x)]      # a line that still wants a name or a number is not one to copy
    return ['### Question', '', p['ask'], '', '### This score', '', *(f'- {x}' for x in p['here']), *([f'- {COPY}'] if p['copy'] else []), '', *(['```text', *p['copy'], '```', ''] if p['copy'] else []), f'![]({q["image"]})', '',
            *(x for l in q.get('looks') or [] for x in (f'{l["name"]}:', '', f'![]({l["image"]})', '')), '### Answer', '', *(['```text', *p['lines'], '```', ''] if p['lines'] else []), *(f'- {x}' for x in p['filling']), f'- {HOW}', '']


def clef_ends(work, systems, at):
    """the left ends of these staves (system, staff), one under another, each with its place"""
    import cv2, numpy as np
    rows = []; number = numbers_down(systems)
    for si, k in at:
        s = systems[si]; st = s['staves'][k]; sp = st['spacing']; page = os.path.join(work, 'rect', f'p-{s["page"]:03d}.png')
        img = cv2.imread(page if os.path.exists(page) else os.path.join(work, 'pages', f'p-{s["page"]:03d}.png')); x = int(s['extents'][0][0]) if s['extents'] else 0
        crop = img[max(0, int(st['top'] - 3 * sp)):int(st['bottom'] + 5 * sp), max(0, int(x - 8 * sp)):int(x + 22 * sp)]
        crop = cv2.resize(crop, (900, max(1, round(crop.shape[0] * 900 / crop.shape[1]))), interpolation=cv2.INTER_AREA)
        head = np.full((44, 900, 3), 255, np.uint8); cv2.putText(head, f'page {s["page"]} system {number[si]} staff {k + 1}', (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
        rows += [head, crop]
    return np.vstack(rows)


def place_shown(work, systems, look):
    """a place read on a page (look: page, box in the pixels the bars are measured on; the "picture" of a question, or one of its "looks"), framed, with the staff under it, if there is one"""
    import cv2
    page = os.path.join(work, 'rect', f'p-{look["page"]:03d}.png')
    img = cv2.imread(page if os.path.exists(page) else os.path.join(work, 'pages', f'p-{look["page"]:03d}.png'))
    x0, y0, x1, y1 = (int(v) for v in look['box'])
    down = sorted((st for s in systems if s['page'] == look['page'] for st in s['staves']), key=lambda st: st['top']); st = next((st for st in down if st['bottom'] > y1), None); sp = (st or down[-1])['spacing']
    cv2.rectangle(img, (int(x0 - .6 * sp), int(y0 - .6 * sp)), (int(x1 + .6 * sp), int(y1 + .6 * sp)), (0, 0, 220), max(2, int(sp / 8)))
    crop = img[max(0, int(y0 - 3 * sp)):int((st or dict(bottom=y1))['bottom'] + 3 * sp), max(0, int(x0 - 16 * sp)):int(x1 + 24 * sp)]; k = min(1.0, 900 / crop.shape[1])
    return cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)


TITLE = 'Questions before the run goes on'
HOW = 'How to fill it in: see the end.'
COPY = 'If that is so on the page, this can be copied to the line under Answer:'
WIDE = 60


def look_at(notices):
    """what only informs (rules.informs), for questions.md and for the report: each with its picture and how to change what is wrong"""
    return ['## For your information (no answer is needed)', ''] + [x for q in notices for x in (f'- {q["note"]}. ' + IN_LETTERS[q['rule']], '', f'  ![]({q["image"]})', '')] if notices else []


def top(n):
    """what the reader is to know first, in three lines"""
    return [f'- {"Nothing to ask" if not n else f"{n} question" + "s" * (n > 1)}. The run waits for your word.',
            '- ' + ('Please look at "What was read" below.' if not n else 'No answer is a must: each question says what happens then.'),
            '- Same command with `--answer "..."`, then with `--go`.']


def what_was_read(fused, voices, plines):
    """the reading as it stands: the voices, the layouts, the systems with their first bars"""
    ids, where = layout_ids(voices); count = collections.Counter(i for ss in where.values() for _, _, i in ss); fb = first_bars(fused)
    L = ['## What was read', '', f'Voices found: {", ".join(voices["voices"])}', '', 'Staves top to bottom (v: voice, k: keyboard, i: instrument, s: skipped):', '']
    L += [f'- {i}: {k} ({count[i]} system{"s" * (count[i] != 1)})' for k, i in ids.items()] + ['']
    L += ['Systems page by page, top to bottom, each with the number of its first bar as counted here:', '']
    L += [f'- p{p}: {" ".join(f"{i} (bar {fb[si]})" for _, si, i in ss)}' for p, ss in where.items()] + ['']
    if any(s.get('rests') for s in fused['systems']):
        no = playing_order.numbers(fused['systems'])
        L += ['Bars of rest put in by your answer are counted with the others: ' + '; '.join(
            ' and '.join([f'{b} before bar {no[si][c]}'] * (b > 0) + [f'{h + bool(sign)} from bar {no[si][c] + (not sign)} on'] * (h > 0 or sign > 0))
            for si, s in enumerate(fused['systems']) for c in sorted(s.get('rests') or {}) for b, h, sign in [playing_order.put_in(s, c)]) + '.', '']
    return L + ((['Percussion staves (one line each, above the voices):', ''] + plines + ['']) if plines else [])


def how_to_answer(ans):
    """what holds for every score, said once, at the end"""
    L = ['## How to answer', '', *GENERAL]
    on = set(ans.get('reading_options') or [])
    L += ['### Notation that is read only when you say the score has it', '', 'Say it in your answer, or set "reading_options" in answers.json:', '']
    L += [f'- {d} ({"ON" if w in on else "off"}: {w})' for w, d in omr.SWITCHES.items()] + ['']
    L += ['### Settings', '', 'Say what you want changed in your answer, or set "settings" in answers.json:', '']
    return L + [f'- {k}: {setting(ans, k) or d.get("shown", "")}' + ('' if (ans.get('settings') or {}).get(k) else ' (default)') + f'. {d["about"]}' for k, d in SETTINGS.items()]


def laid_out(L):
    """the lines of the page, long ones told apart; a line to copy and a picture stay whole"""
    out, held = [], False
    for x in L:
        held ^= x.startswith('```')
        out += [x] if held or x.startswith(('```', '#', '![', '  ![')) else told_apart(x)
    return out


# what holds for every score. The lines in it are examples: a page handed in whole is read without what is printed on it (answer.py, filled_in)
GENERAL = '''In your own words (the local model reads them), or written out as below, which is taken as it stands. A line of a question can be copied with your own names, pages and bars in it. You can also hand in this whole page filled in: only what you wrote into it is read. What is offered to be copied counts only once you have copied it to the line under Answer.

In a line to fill in, a capital letter where a number belongs (bars A-B, xN) and the word {name} stand for what you put there. A line handed in with one of them still in it is not used, and you are told.

Other words are read by the local model, which can misread them: look at every line under "What this answer changes" before you run it with --go.

### Without an answer

What was read stays as it is, and is done as the question says. A staff left as "?" is taken as it was read.

### Which one holds

- What you say goes before what was read.
- What you say of one system goes before what you say of its layout, and what you say of some bars before what you say of the system.
- Two answers about the same place that do not say the same: neither is used, and you are told.
- In place of --answer you can write answers.json next to job.json.

### Who is on a staff

- `L2: S+A, T+B, piano, piano`: every system of layout L2, top to bottom.
- `L2 p8 s3: T, B, piano, piano`: the third system on page 8 alone.
- `pages 6-11 L2: T, B, piano, piano`: the systems of layout L2 on pages 6 to 11. What you say of one system goes before it.
- `L2: 1=S+A, 2=T+B`: the same with the number of each staff. Between two staves a comma or a new line.
- Names: a voice (S, A1, Tenor Solo), two voices on one staff (S+A), piano, an instrument (double bass), skip (no music to be played: an ossia, a table).
- `bar 29: T, B, piano, piano`: where the voices change staff inside a system, what the staves are from bar 29 to the end of that system.
- `bar 29 from staff note 3: T, B, piano, piano`: the same from the third note of that bar (a staff note is counted on the whole staff, here on the topmost staff whose voices change, the notes of all its voices together; rests are not counted).
- `bar 51 swap B`: where the lines of a divided voice cross, the whole bar.
- `bar 51 from staff note 2 swap B`: the same from the second note of the staff that holds B (the notes of all its voices are counted together).

- `page 8 system 2 staff 1 bars 56-57 are S Solo`: some bars of one staff alone.

### A note that is wrong or missing

A note is named by its bar, its voice and its place among the notes of that voice in the bar (rests are not counted, nor the notes of another voice on the same staff). Only the voice you name is changed. C4 is middle C; F#4, Bb3. Notes are named as they sound: a tenor in a treble clef sounds an octave lower than it is printed. The reply says which note was meant.

- `bar 12 note 3 A set G4`: the third note of the altos in bar 12 becomes a G4; it keeps its length.
- `bar 12 note 3 A change E4 to G4`: of the notes the altos have there, the one the program reads as E4 becomes a G4. Without the octave of the new note (`bar 12 note 3 A change E4 to G`) it is the nearest one.
- `bar 12 note 3 A add E4`: an E4 sounds together with it.
- `bar 12 note 3 A drop`: it is taken away; `bar 12 note 3 A drop E4`: only the E4.
- `bar 12 beat 2.5 A insert E4 len 0.5`: a note where none was read, with its beat and its length in quarter notes (the first beat is 1).
- `bar 12 note 3 A tie`: it is held into the next note of the altos, which must have the same pitch, also where that is the first of the next bar. `bar 12 note 3 A untie`: there is no tie, the next note is sung anew. Name the note the tie begins at.
- `bar 12 note 3 A len 1.5`: it is 1.5 quarter notes long (`len dotted quarter` is the same); the notes behind it stay where they are.
- `bar 12 A lengths 1.5 0.5 1 1`: how long every note and rest of the altos in the bar is, one after another; the notes move with it. As many lengths as the program has notes and rests there, and together as long as the bar.
- Where several notes begin together, name one: `bar 12 note 3 A tie E4`, `bar 12 note 3 A E4 len 1.5`.
- `bar 12 note 3 right hand change E4 to G4`: the upper staff of a keyboard written on two, `left hand` the lower one. All the lines above can be written with them; the notes that begin together on that staff count as one.

### How long a bar is

- `bar 12 is 3 beats long`: a beat is a quarter note here, whatever the time signature. A bar of 6/8 is 3 beats long, one of 2/2 is 4.
- `bars 12-13, 20 are 2.5 beats long`: several bars; it holds for all staves of a bar.
- `bar 12 is 6 eighth notes long`: the same as 3 beats.
- `bar 12 is as long as read`: takes it back.

### Fermatas

A fermata slows all voices down, whichever staff it is printed on.

- `bar 12 has no fermata`: nothing is slowed down in that bar. `bars 12-13, 20 have no fermata`: several bars.
- `bar 12 has a fermata on beat 3`: or `bar 12 beat 3 has a fermata`. A beat is a quarter note, the first is 1, and a note or a rest must begin there.
- `bar 12 beat 3 has no fermata`: that one alone is taken away.
- `bar 12 beat 3 S has a fermata`: only what is on the staff of S is marked in the score file; the voices still slow down together.
- `bar 12 beat 3 S C4 has a fermata`: of the notes and rests that begin there, this one alone. For a rest write "rest" in place of C4.
- `bar 12 fermatas as read`: takes back what you said of that bar.

### An 8 under a treble clef

- `page 8 system 2 staff 3 sounds an octave lower`: or `sounds as written`.

### How many bars a system has

- `page 3 system 2 has 5 bars`: where another number was read. The bars after it are counted anew.
- `page 3 system 2 has as many bars as read`: takes it back.

### Two systems that are one, one that is two

- `page 7 system 2 is two systems, the first has 4 staves`: the staves of two systems were put into one. Say this before anything else about that page too.
- `page 5 systems 1+2 are one system`: a staff was cut off from the system it belongs to. Say this before anything else about that page: its systems and bars are counted anew afterwards.

### Bars not played in the order they are printed

- `repeat 113-120 x3`: these bars are played three times in all.
- `after bar 72 go back to bar 10, stop at bar 49`: D.S. or D.C. al Fine.
- `after bar 40 go back to bar 1, after bar 20 go to bar 41`: al Coda.
- `with repeats` behind it: the repeats are taken again after the jump.
- `after bar 72 no jump`: takes one back.
- `bars 36-45 are the first ending`: these bars are left out the last time a repeat is played.
- `bars 36-45 are no first ending`: none are.
- `leave out bars 6-7`: these bars are not played at all; `do not leave out bars 6-7` takes it back.

### Bars a voice sings only some of the times

- `S sings bars 7-9 only the 2nd time`: also `the 1st and 3rd time`, `the last time`; several voices: S, A.
- `S sings bars 7-9 every time`: takes it back.

### Bars of rest

Where one sign stands for several bars of rest (a thick line with a number over it):

- `before bar 20 rest 16 bars`: the usual form.
- `after bar 20 rest 16 bars`: at the end of the piece.
- `bar 20 is 16 bars of rest`: the sign itself was counted as bar 20.
- The bars after it are counted anew afterwards; all bar numbers of one answer are the ones of the list above.

### Tempo

- `tempo half = 60`: what the score prints at the beginning, the note and its number. The notes: %s.
- `tempo 72`: a number alone counts quarter notes.
- It holds up to the next tempo number read in the score; from there on the printed numbers are played.

### Numbers of bars

Bars are counted by this program (the list above gives the first bar of every system) and can differ from the numbers printed in the score. A bar can also be named as `page 2 system 3 bar 1`.
'''.replace('{name}', NAME_HERE).replace('%s', tempos.WHICH).split('\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--out')
    ap.add_argument('--not-confirmed', action='store_true', help='list also what a confirmed reading no longer lists (run.py, where the reading is another one now)')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    fused = playing_order.with_rests(BAR.rules(work), answers_in_force(a.job, work)); voices = json.load(open(os.path.join(work, 'voices.json')))
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out')
    os.makedirs(os.path.join(out, 'questions'), exist_ok=True)
    for old in glob.glob(os.path.join(out, 'questions', 'q*.png')) + glob.glob(os.path.join(out, 'questions', 'look*.png')):      # pictures of an earlier round of questions
        os.remove(old)
    qs = find(fused, voices, answers_in_force(a.job, work), image_tops(work))
    pq, plines = percussion_questions(work, fused['systems'])
    qs += [] if load_answers(a.job).get('confirmed') and not a.not_confirmed else pq
    ids, where = layout_ids(voices); L = []
    import cv2; asked = [q for q in qs if not rules.informs(q)]; notices = [q for q in qs if rules.informs(q)]         # what only informs has no number and is no question
    for n, q in [*enumerate(asked, 1), *enumerate(notices, 1)]:
        s = q['aside'] if 'aside' in q else fused['systems'][q['system']]; sp = s['staves'][0]['spacing']
        img = cv2.imread(os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'))
        crop = img[max(0, int(s['staves'][0]['top'] - (34 if q.get('above') else 4) * sp)):int(s['staves'][-1 if not q.get('above') else 0]['bottom'] + 5 * sp)]
        crop = clef_ends(work, fused['systems'], q['clefs']) if 'clefs' in q else place_shown(work, fused['systems'], q['picture']) if 'picture' in q else img if q.get('whole') else crop; k = min(1.0, 1600 / crop.shape[1])
        q['image'] = f'questions/{"look" if q in notices else "q"}{n}.png'
        cv2.imwrite(os.path.join(out, q['image']), cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))
        if q in notices:
            continue
        for i, l in enumerate(q.get('looks') or [], 1):
            l['image'] = f'questions/q{n}-{i}.png'; cv2.imwrite(os.path.join(out, l['image']), place_shown(work, fused['systems'], l))
        L += [f'## {n}. {q["kind"]}: page {q["page"]}, system {s["system"] + 1}', '', *shown(q, s, ids)]
    L = [f'# {TITLE}', '', *top(len(asked)), '', *L, *look_at(notices), *what_was_read(fused, voices, plines), *how_to_answer(load_answers(a.job))]
    open(os.path.join(out, 'questions.md'), 'w').write('\n'.join(laid_out(L)) + '\n')
    dump_atomic([{k: v for k, v in q.items() if k != 'parts'} for q in qs], os.path.join(work, 'questions.json'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(questions=len(asked), kinds=dict(collections.Counter(q['kind'] for q in asked)), notices=len(notices))))
    sys.exit(3 if asked else 0)


if __name__ == '__main__':
    main()
