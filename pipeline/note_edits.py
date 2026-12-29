"""Notes the user writes by hand (answers.json "notes"), where several voices share a staff: only the voice that was named is changed.

    bar 12 note 3 A set G4              the third note of A
    bar 12 note 3 A change E4 to G4     of the notes A has there, the one read as E4
    bar 12 note 3 A drop [E4], add E4;  bar 12 beat 2.5 A insert E4 len 0.5
    bar 12 note 3 A tie [E4], untie     the note is held into the next one of the voice, also over the end of the bar; or is not
    bar 12 note 3 A [E4] len 1.5        how long it is; the notes behind it stay where they are
    bar 12 A lengths 1.5 0.5 1 1        how long every note and rest of the bar is, one after another: they move with it
    bar 12 note 3 right hand ...        the same for one staff of a keyboard written on two

What the staff holds is dealt out to its voices first (export.build), and the change is made in what the voice got. On a staff of one voice the change
is made in the staff (export.by_hand), as ever. An answer kept from before voices were kept with it changes every voice of the staff, as it did when it
was given; the report says so. Pitches are as they sound.

A tie that was read stays with a note that is changed as long as it still leads to a note of its pitch; where it leads to none it is none, and the
note ends where it is written (settle)."""
import re
from fractions import Fraction as F

STEP = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
midi = lambda p: 12 * (int(p[2]) + 1) + STEP[p[0]] + int(p[1])
name = lambda p: p[0] + ('#' * p[1] if p[1] > 0 else 'b' * -p[1]) + ('' if p[2] is None else str(p[2]))
PITCH = r'[A-Ga-g][#b♯♭]{0,2}(?:\d(?!\d))?(?![A-Za-z0-9])'          # with its octave or without


def pitches(text):
    """the notes of a text: [step, alteration, octave or None]"""
    return [[st.upper(), sum({'#': 1, '♯': 1, 'b': -1, '♭': -1}[x] for x in acc), int(o) if o else None] for st, acc, o in re.findall(r'([A-Ga-g])([#b♯♭]{0,2})(\d)?', text or '')]


def nearest(p, to):
    """a note named without its octave, in the octave that brings it nearest to the note `to`; None where two are as near"""
    at = sorted((abs(midi([*p[:2], o]) - midi(to)), o) for o in range(0, 10))
    return None if at[0][0] == at[1][0] else [*p[:2], at[0][1]]


HANDS = ('right hand', 'left hand')
HAND = r'(?i:(?:the\s+)?(?:right|left)[\s-]*hand|\bRH\b|\bLH\b)|右手|左手'


def hand(text):
    """'RH', 'the left hand', '左手' -> 'right hand', 'left hand'; None for anything else"""
    return None if not re.fullmatch(HAND, text.strip()) else HANDS[bool(re.search(r'(?i)left|^LH$|左', text.strip()))]


_KINDS = (('sixteenth', r'sixteenth|16th|十六分', F(1, 4)), ('eighth', r'eighth|8th|♪|八分', F(1, 2)), ('quarter', r'quarter|crotchet|♩|四分', F(1)), ('half', r'half|minim|𝅗𝅥|二分', F(2)), ('whole', r'whole|semibreve|全', F(4)))
LONG = (r'(?i:\d+(?:\.\d+|\s*/\s*[1-9]\d*)?(?![\d./]*(?:th|分))|(?:dotted[\s-]+|[附付][點点]\s*)?(?:' + '|'.join(k for _, k, _ in _KINDS) + r')(?:[\s-]*notes?|\s*音符)?)')


def long(text):
    """'1.5', '3/2', 'dotted quarter', '附點四分音符' -> quarter notes; 0 for nothing that has a length"""
    t = re.sub(r'\s', '', text)
    if re.fullmatch(r'\d+(?:\.\d+|/[1-9]\d*)?', t):
        return F(t).limit_denominator(48)
    return next(q for _, k, q in _KINDS if re.search(f'(?i){k}', text)) * (F(3, 2) if re.match(r'(?i)\s*(?:dotted|[附付][點点])', text) else 1)


def quarters(x):
    """a length as it is written in a reply, in quarter notes"""
    return f'{float(x):g}' if F(x).denominator in (1, 2, 4, 8, 16) else str(F(x))


def owner(role, x):
    """the voice of a staff shared by several (role: what the staff is at that moment) that an edit is of; None: it is made in the staff"""
    return x['voice'] if len(role['voices']) > 1 and x.get('voice') in role['voices'] else None


def flagged(new, gone):
    """whether a note that comes in place of others has the tie of the one it is put in place of: one for one, else it is not known whose it was"""
    return len(new) == 1 and len(gone) == 1 and bool(gone[0])


def shared_out(new, at):
    """each of the notes written at a moment goes to one of the notes read there, not to every one: to that which has its pitch, else to the longest of those
    that lose theirs, else to the longest. at: [(the pitches, how long)] -> [the new notes of each]"""
    out = [[] for _ in at]; long = lambda ks: max(ks, key=lambda k: at[k][1])
    losing = [k for k, (ps, _) in enumerate(at) if not any(p in ps for p in new)]
    for p in new:
        has = [k for k, (ps, _) in enumerate(at) if p in ps]
        out[long(has or losing or range(len(at)))].append(p)
    return out


def several_told(before, after):
    """for the reply: what became of the notes read apart from each other where one moment of a voice was changed, and [] where there was one only.
    before, after: [([the notes, as pitches], how long they are written)] of that moment"""
    if len(before) < 2:
        return []
    say = lambda ps, d: f'{" ".join(name(p) if p else "a note without pitch" for p in ps)} ({quarters(d)} quarter note{"s" * (d != 1)})'
    was = [(tuple(p) if p else p, d) for ps, d in before for p in ps]; now = [(tuple(p) if p else p, d) for ps, d in after for p in ps]
    stay = [x for x in now if x in was]; new = [x for x in now if x not in was]
    return [f'the program had {len(before)} separate notes there, {" and ".join(say(*x) for x in before)}: ' + '; '.join(
        [' and '.join(say([p], d) for p, d in stay) + (' stay' if len(stay) > 1 else ' stays') + ' as read' if stay else 'none of them stays'] + ([' and '.join(say([p], d) for p, d in new) + ' written there'] if new else []))]


def timed(group, at, dur):
    """a note (and what sounds with it) moved to a moment and given a length, with the grace notes that take their time from its beginning (export.sounded)"""
    small = sorted((e for e in group if e['grace']), key=lambda e: e['onset']); step = min(F(1, 8), dur / (2 * len(small))) if small else F(0)
    for i, e in enumerate(small):
        e.update(onset=at + i * step, dur=step)
    for e in group:
        if not e['grace']:
            e.update(onset=at + len(small) * step, dur=dur - len(small) * step)
    for e in group:
        e['place'] = e.get('place', e['written']); e['written'] = at


def moments(x):
    """an answer about the lengths of a whole bar: {where a note was read: (where it begins now, how long it is)}"""
    out, t = {}, F(0)
    for on, d in zip(x['from'], x['durs']):
        out[F(on)] = (t, F(d)); t += F(d)
    return out


def change(events, x, inserted=()):
    """an edit made in what one voice got of a staff in a bar. events: those of the voice from that staff, each with `written`, where its note is written
    (a grace note before it takes a part of its time) -> the events after it"""
    on, new = F(x['onset']), [tuple(p) for p in x.get('pitches') or []]; of = midi(x['of']) if x.get('of') else None
    if x['op'] == 'insert':
        return events + list(inserted)
    if x['op'] == 'lengths':
        for w, (at, dur) in moments(x).items():
            timed([e for e in events if e.get('place', e['written']) == w], at, dur)
        return events
    at = [e for e in events if e['written'] == on]; main = [e for e in at if not e['grace']]
    if of is not None:
        main = [e for e in main if any(p == of for p, _ in e['notes'])][:1]
    if x['op'] in ('tie', 'untie'):
        for e in main:
            e['notes'] = [(p, x['op'] == 'tie' if of in (None, p) else t) for p, t in e['notes']]
        return events
    if x['op'] == 'len':
        for e in main:
            if len(e['notes']) > 1 and of is not None:          # the others of the chord keep theirs
                events = events + [dict(e, notes=[n for n in e['notes'] if n[0] != of])]; e['notes'] = [n for n in e['notes'] if n[0] == of]
            e['dur'] = max(F(x['dur']) - (e['onset'] - e['written']), F(x['dur']) / 2)
        return events
    if x['op'] == 'add':
        new = [p for p in new if not any(midi(p) == q for e in main for q, _ in e['notes'])]
    out = shared_out([midi(p) for p in new], [([q for q, _ in e['notes']], e['dur'] if {q for q, _ in e['notes']} - e['unsure'] else F(0)) for e in main]) if main else []          # last one it is not certain to have
    gone = [t for e in main for p, t in e['notes'] if (of is None or p == of) and p not in [midi(q) for q in new]] if x['op'] == 'set' else []
    was = {q for e in main for q, _ in e['notes']}; fresh = [p for p in new if midi(p) not in was]
    for e, mine in zip(main, out):
        kept = list(e['notes']) if x['op'] == 'add' else [(p, t) for p, t in e['notes'] if of is not None and p != of]
        came = [p for p in new if midi(p) in mine and midi(p) not in [q for q, _ in kept]]; had = dict(e['notes'])
        e['hand'] = e['hand'] | {midi(p) for p in came if p in fresh} if x['op'] == 'add' or len(fresh) < len(new) else set()          # as in export.by_hand
        e['notes'] = sorted(kept + [(midi(p), had.get(midi(p), flagged(fresh, gone)) if x['op'] != 'add' else False) for p in came], key=lambda z: -z[0])
        e['spell'] = {**e['spell'], **{midi(p): p for p in came}}; e['unsure'] = e['unsure'] & {q for q, _ in kept}; e['added'] = e['added'] & {q for q, _ in kept}
    left = [e for e in at if not e['grace'] and e['notes']]
    return [e for e in events if e['notes'] and (e['written'] != on or left)]


def goes_on(e, p, behind):
    """whether a note tied on meets the one it is tied to among what sounds behind it, as export.flatten joins them"""
    (row, of) = e.get('row') or (0, 1)
    return any(p in [q for q, _ in x['notes']] and ((x.get('row') or (0, 1))[0] == row or (x.get('row') or (0, 1))[1] != of) for x in behind)


def behind(bars, order, ev, i, e):
    """what stands where a note ends, for every time its bar is played: [(the bar, what begins there)]; the bar None: there the piece ends"""
    end = e['onset'] + e['dur']; L = bars[i]['L']; out = []
    for to in [b for a, b in zip(order, [*order[1:], None]) if a == i]:
        to = i if end < L else to
        out.append((to, [] if to is None or end > L else [x for x in ev[to] if x['onset'] == (end if end < L else 0)]))
    return out


def settle(bars, tracks, edited, order):
    """the ties at the notes the user changed, in the bars as they are played: one that leads to a note of its pitch, if only one of the times, stays, and
    its note is written however it goes on (`tied`: it is in the files of the lines too); one that never does is taken away: its note ends where it is written.
    In a keyboard, where all notes are written, `tied` is only what the user says is tied
    edited: [(the bar, staff, which of the hands, the edit, the names of the tracks it is in)]"""
    at_ = {id(b): k for k, b in enumerate(bars)}; place = lambda b: (bars[b]['page'], bars[b]['system'])
    for i, staff, hand_, x, who in [(at_[id(b)], *rest) for b, *rest in edited if id(b) in at_]:
        on = None if x['op'] == 'lengths' else F(x['onset'])
        of = {midi(p) for p in [x['of'], *(x.get('pitches') or [])]} if x.get('of') else {midi(p) for p in x['pitches']} if x['op'] in ('add', 'insert') else None          # the notes it is about; None: all there
        for ev in [tracks[name] for name in tracks if name in who]:
            here = [e for e in ev[i] if e['staff'] == staff]; at = {e['written'] for e in here if on is None or e.get('place', e['written']) == on} or {on or F(0)}
            here = [(i, e) for e in here if e['written'] in at or e['onset'] + e['dur'] in at]
            for b in {a for a, b in zip(order, order[1:]) if b == i} if F(0) in at else ():
                here += [(b, e) for e in ev[b] if e['onset'] + e['dur'] == bars[b]['L'] and (e['staff'] == staff if place(b) == place(i) else e.get('hand_', hand_) == hand_)]
            for b, e in here:
                own = {p for p, _ in e['notes'] if of is None or p in of}          # the others are as they were read
                stay = {p for p, t in e['notes'] if t and p in own and any(goes_on(e, p, xs) for _, xs in behind(bars, order, ev, b, e))}; e['notes'] = [(p, p in stay if p in own else t) for p, t in e['notes']]
                if 'row' in e or x['op'] == 'tie':
                    e['tied'] = stay | set(e.get('tied', ())) - own


class Heard:
    """what each voice has, as the program reads it: for the reply to an answer about one note"""
    def __init__(self, fused, voices, answers):
        import as_read, export, playing_order, questions
        rows = [[{k: x for k, x in r.items() if k not in (*as_read.BY_BAR, 'changes')} for r in v['staves']] for v in voices['systems']]
        # the rows of voices.json hold what earlier answers made of them; with those in force now, the places a voice changes staff are all in `answers`
        for row, v in zip(rows, voices['systems']):
            for x, r in zip(row, v['staves']):
                if r.get('changes') and not r.get('answered'):
                    x['changes'] = r['changes']
        questions.apply_answers(rows, fused['systems'], answers)
        on = dict.fromkeys([*voices['voices'], *(n for row in rows for r in row for y in [r, *(r.get('changes') or [])] for n in y.get('voices') or [])])
        self.fused, self.at = fused, playing_order.slots(fused['systems']); said = playing_order.said_order(answers.get('order'), fused['systems'])[0]
        self.bars, self.per, _, self.acc = export.build(fused, dict(voices, voices=list(on), systems=[dict(v, staves=row) for v, row in zip(voices['systems'], rows)]), None, said)
        self.order = playing_order.bar_order(self.bars, said, [])

    def track(self, who):
        return self.acc['piano'] if who in HANDS else self.per[who]

    def bar(self, si, col):
        s = self.fused['systems'][si]; return self.at.index(f'p{s["page"]}.s{s["system"]}.b{col}')

    def of(self, voice, si, k, col):
        """the notes a voice has from staff k in bar col of system si: [(where it was read, the note, whether it is known to be its own)]; of a cross head: None for the note"""
        return [(e.get('place', e['written']), e['spell'].get(p), p not in e.get('unsure', ())) for e in self.track(voice)[self.bar(si, col)] if e['staff'] == k and not e['grace'] for p, _ in e['notes']]

    def held(self, voice, si, k, col):
        """the same with its length as it is written: [(where it was read, where it begins, how long it is, the note as a number)], in order"""
        return sorted((e.get('place', e['written']), e['written'], e['onset'] + e['dur'] - e['written'], p) for e in self.track(voice)[self.bar(si, col)] if e['staff'] == k and not e['grace'] for p, _ in e['notes'])

    def apart(self, voice, i, k, on):
        """the notes a voice has from staff k at one moment of bar i, those read together in one: [([the notes], how long they are written)], the highest first"""
        here = [e for e in self.track(voice)[i] if e['staff'] == k and not e['grace'] and e.get('place', e['written']) == on and e['notes']]
        return sorted((([e['spell'].get(p) for p, _ in e['notes']], e['onset'] + e['dur'] - e['written']) for e in here), key=lambda x: -max((midi(p) for p in x[0] if p), default=0))

    def next(self, voice, i, e, p):
        """[(whether a note tied on goes on there, in words what stands there)], one for every time the bar is played"""
        def word(to, xs):
            if to is None:
                return 'the piece ends there'
            if voice in HANDS:
                xs = [x for x in xs if x['staff'] == e['staff'] or (self.bars[to]['page'], self.bars[to]['system']) != (self.bars[i]['page'], self.bars[i]['system'])]
            return (f'bar {to + 1} begins with ' if to != i else 'there comes ') + (' '.join(name(x['spell'][q]) if q in x['spell'] else 'a note without pitch' for x in xs for q, _ in x['notes']) or 'no note')
        return [(goes_on(e, p, xs), word(to, xs)) for to, xs in behind(self.bars, self.order, self.track(voice), i, e)]

    def twice(self, voice, i, e, p):
        """where a note would be tied to one that is there more than once: (the bar, where in it, the notes there, each once), else None"""
        for to, xs in behind(self.bars, self.order, self.track(voice), i, e):
            if to is not None and sum(p in dict(x['notes']) and x['staff'] == e['staff'] for x in xs) > 1:
                return to, xs[0].get('place', xs[0]['written']), list({q: x['spell'][q] for x in xs for q, _ in x['notes'] if q in x['spell']}.values())
        return None

    def ties(self, voice, i, k):
        """the notes with a tie that end in bar i or where it begins: {(bar, staff, where it was read, note): (its name, where it ends in its bar, next)}"""
        near = {i, *(a for a, b in zip(self.order, self.order[1:]) if b == i)}; out = {}
        for b in sorted(near):
            for e in self.track(voice)[b]:
                if not e['grace'] and (b != i or e['staff'] == k):
                    out.update({(b, e['staff'], e.get('place', e['written']), p): (name(e['spell'][p]) if p in e['spell'] else 'a note without pitch', e['onset'] + e['dur'], self.next(voice, b, e, p)) for p, t in e['notes'] if t})
        return out


def but_not(nxt):
    """the times a bar is played in which a tie of it is none, in words ('' for none)"""
    return ''.join(f', but not time {t} the bar is played ({word})' for t, (met, word) in enumerate(nxt, 1) if not met)


class Later:
    """parts of a reply that are only known when all of the answer is read: a mark stands for each until then"""
    def __init__(self):
        self.parts = []

    def __call__(self, say):
        """say() -> the words -> what stands for them so far"""
        self.parts.append(say); return f'\0{len(self.parts) - 1}\0'

    def written(self, lines):
        return [re.sub(r'\0(\d+)\0', lambda m: self.parts[int(m.group(1))](), x) if '\0' in x else x for x in lines]


class Ties:
    """what an answer does to ties, told by what is there when all of it is done: two notes that are tied can be changed one after the other, and the tie that leads
    nowhere after the first of them stays after the second. Every tie is followed from line to line (its note can get another name), and told once, at the
    last line that did something to it"""
    def __init__(self):
        self.all = []

    def find(self, u, key):          # both hands are one track, and a tie of either is told once
        return next((x for x in self.all if x['voice'] == u and x['key'] == key), None)

    def step(self, line, u, i, k, was, now, on=None, gone=(), came=()):
        """one line of the answer. was, now: Heard.ties before and after it; on: the moment it is about, as read, or None for the whole bar; gone, came: the
        note it takes away and those it puts there"""
        u = HANDS[0] if u in HANDS else u
        for key, (called, _, nxt) in was.items():
            if not self.find(u, key):
                self.all.append(dict(voice=u, key=key, first=(key, called, nxt), last=[m for m, _ in nxt], line=None))
        for x in [x for x in self.all if x['voice'] == u and (x['key'] in was or x['key'][:2] == (i, k))]:
            b, st, at, p = key = x['key']
            came_ = [q for q in came if (b, st, at, q) not in was]          # one that was there has its own tie
            if key not in now and b == i and at == on and p in gone and came_:
                key = next(((b, st, at, q) for q in came_ if (b, st, at, q) in now), (b, st, at, came_[0]) if len(came_) == 1 else key)
            last = [m for m, _ in now[key][2]] if key in now else None
            if (key, last) != (x['key'], x['last']):
                x.update(key=key, last=last, line=line)
        for key, (called, _, nxt) in now.items():
            x = self.find(u, key)
            if not x:
                self.all.append(dict(voice=u, key=key, first=None, last=[m for m, _ in nxt], line=line))
            elif x['last'] is None:         # it leads to a note again
                x.update(last=[m for m, _ in nxt], line=line)

    def by_hand(self, u, key):
        """a tie a line of the answer gives or takes away: that line says so itself"""
        u = HANDS[0] if u in HANDS else u
        self.all = [x for x in self.all if (x['voice'], x['key']) != (u, key)]; x = dict(voice=u, key=key, first=None, last=None, line=None, given=True); self.all.append(x); return x

    def told(self, line, heard):
        """the sentences of one line. heard: Heard with all of the answer"""
        out = []
        for x in [x for x in self.all if x['line'] == line]:
            b, k, at, p = x['key']; new = heard.ties(x['voice'], b, k).get(x['key']); after = [m for m, _ in new[2]] if new else []; where = f'bar {b + 1}, beat {quarters(at + 1)}'
            first, called, nxt = x['first'] or (x['key'], '', []); met = [m for m, _ in nxt]
            if any(after):
                if x['first'] and after == met and first == x['key']:
                    continue
                out.append(f'{new[0]} ({where}) ' + ('stays tied to the next note' if any(met) or x.get('given') else 'was read with a tie, which leads to the next note now') + but_not(new[2]))
            elif x['first'] and not (new and first == x['key'] and not any(met)):
                there = any(e['staff'] == k and e.get('place', e['written']) == at and p in dict(e['notes']) for e in heard.track(x['voice'])[b] if not e['grace'])
                out.append(f'the tie from {called} ({where}) ' + ('goes with that note' if not there else
                           ('is taken away, for it leads to no note of its pitch now' if any(met) else 'leads to no note of its pitch and is taken away') + ': the note ends where it is written'))
        return out

    def next(self, x, heard):
        """what stands behind the note of a tie that was given, or None where it is not tied in the end"""
        new = heard.ties(x['voice'], x['key'][0], x['key'][1]).get(x['key']); return new[2] if new else None
