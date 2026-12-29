"""What a reply says of ties is what comes out, also where one answer changes two notes that are tied; and every line a reply shows between quotation marks is taken when it is handed in."""
import json, random, re
from fractions import Fraction as F
import pytest
import test_ties_lengths_hands as T
from test_ties_lengths_hands import N, heard, piece, say
from test_forms_take_effect import CHINESE, REFUSED, SHOWN, drawn  # noqa: F401
import answer, export, note_edits

LINE = [[N(0, 2, 'E5'), N(2, 2, 'E5', tie=('E5',))], [N(0, 2, 'E5'), N(2, 1), N(3, 1, 'G5', tie=('G5',))], [N(0, 1, 'G5'), N(1, 1, 'F5', tie=('F5',)), N(2, 2, 'F5')], [N(0, 4, 'F5')]]
PAIR = [[N(0, 2, 'C5'), N(0, 2, 'F4'), N(2, 2, 'E5', tie=('E5',)), N(2, 2, 'G4', tie=('G4',))], [N(0, 2, 'E5'), N(0, 2, 'G4'), N(2, 2, 'D5', tie=('D5',)), N(2, 2, 'A4')], [N(0, 4, 'D5'), N(0, 4, 'A4')], [N(0, 4, 'D5'), N(0, 4, 'A4')]]
CHORDS = [[N(0, 2, 'E5', 'C5'), N(2, 2, 'E5', 'C5', tie=('E5', 'C5'))], [N(0, 2, 'E5', 'C5'), N(2, 2, 'D5', tie=('D5',))], [N(0, 2, 'D5'), N(2, 2, 'B4')], [N(0, 4, 'B4')]]
S, SA, SS = piece((LINE, ['S'])), piece((PAIR, ['S', 'A'])), piece((CHORDS, ['S']))
LOW = [[dict(e, pitches=[[s, a, o - 3] for s, a, o in e['pitches']]) for e in b] for b in PAIR]          # the hands have no note in common: one that both have goes on in either
KEYS = piece((LINE, ['S']), (CHORDS, []), (LOW, [])); PIECES = {'one voice': (S, ['S']), 'two voices': (SA, ['S', 'A']), 'chords': (SS, ['S']), 'keyboard': (KEYS, ['right hand', 'left hand'])}
WHERE = r'(?P<who>[A-G][#b]*\d) \(bar (?P<bar>\d+), beat (?P<beat>[\d./]+)\)'
SAYS = [(re.compile(WHERE + r' (?:stays tied to the next note|was read with a tie, which leads to the next note now)'), True), (re.compile(r'the tie from ' + WHERE + r' (?:is taken away|leads to no note of its pitch and is taken away)'), False)]
midi = lambda x: note_edits.midi(note_edits.pitches(x)[0])


def ties(p, out, who):
    """{(bar, beat, pitch): whether it sounds on into the next note, None where that cannot be heard}, by what is played: a note that ends where it is written is not tied"""
    f, v = p; has = note_edits.Heard(f, v, out); got = {}
    if who in note_edits.HANDS:         # one hand alone: the other can have the same note
        k = [i for i, r in enumerate(v['systems'][0]['staves']) if r['role'] == 'keyboard'][note_edits.HANDS.index(who)]; played = export.flatten(has.bars, has.order, [[e for e in ev if e['staff'] == k] for ev in has.track(who)])[0]
    else:
        k, played = None, heard(p, out)[0][who]
    for i, ev in enumerate(has.track(who)):
        for e in [e for e in ev if k in (None, e['staff'])]:
            for q, _ in e['notes']:
                a, b = 4 * i + e['onset'], 4 * i + e['onset'] + e['dur']
                if any(x is not e and q in dict(x['notes']) and x['onset'] < e['onset'] + e['dur'] and e['onset'] < x['onset'] + x['dur'] for x in ev):          # there twice at once: which of them sounds on cannot be heard
                    got[i + 1, float(e.get('place', e['written'])) + 1, q] = None; continue
                got[i + 1, float(e.get('place', e['written'])) + 1, q] = any(z == q and x <= a + .01 and x + y > b + .01 for x, y, z in played)
    return got


def check(p, whos, lines, out=None):
    """hands the lines in as one answer -> what was said"""
    before = {u: ties(p, out or {}, u) for u in whos}; told, bad, new = say(p, '\n'.join(lines), out=json.loads(json.dumps(out or {}))); after = {u: ties(p, new, u) for u in whos}
    named = {u: set() for u in whos}; once = set(); assert not any('\0' in x for x in told + bad)
    for x in told:
        u = next(u for u in whos if re.search(rf'(?:of|for|lengths of) {u}\b', x.split(';')[0]))
        for pat, tied in SAYS:
            for m in pat.finditer(x):
                at = (int(m['bar']), float(F(m['beat']))); q = midi(m['who']); assert (u, at, q) not in once, ('said twice', told); once.add((u, at, q)); named[u].add((*at, q))
                now = after[u].get((*at, q), False); assert now in (None, tied), (lines, x, now)
        for m in re.finditer(r'the tie from ' + WHERE + ' goes with that note', x):
            at = (int(m['bar']), float(F(m['beat'])), midi(m['who'])); assert at not in after[u], (lines, x); named[u].add(at)
        m = re.match(r'bar (\d+), staff \d+ \(.*?\), beat ([\d/]+): (?:the tie from )?([A-G]\S*) of .*? is (tied;|not tied in|taken away: the|taken away, and given)', x)
        if m:
            at = (int(m[1]), float(F(m[2])), midi(m[3])); assert after[u].get(at) in (None,) or after[u][at] == (m[4] in ('tied;', 'taken away, and given')), (lines, x); named[u].add(at)
    for u in whos:          # and nothing is passed over: a tie that came or went is in the reply, by the name of the note before or after
        for at in {a for a in set(before[u]) & set(after[u]) if None not in (before[u][a], after[u][a]) and before[u][a] != after[u][a]}:
            assert at in named[u], (lines, u, at, before[u][at], told)
    for x in quoted(told + bad):          # a line shown is taken as the user finds things after this answer
        t, b, _ = say(p, *x.split('; '), out=json.loads(json.dumps(new))); assert t and not b, (lines, x, b)
    return told, bad, new


def quoted(xs):
    return [q for x in xs for q in re.findall(r'"([^"]+)"', x)]


def test_two_tied_notes_changed_to_one_note_in_one_answer():
    for lines in (['bar 1 note 2 S set F5', 'bar 2 note 1 S set F5'], ['bar 2 note 1 S set F5', 'bar 1 note 2 S set F5']):
        told, bad, out = check(S, ['S'], lines); said = ' '.join(told); assert not bad and 'taken away' not in said and said.count('F5 (bar 1, beat 3) stays tied to the next note') == 1 and (2, 4, 77) in heard(S, out)[0]['S']
    told, _, out = check(S, ['S'], ['bar 1 note 2 S set F5']); assert 'the tie from E5 (bar 1, beat 3) is taken away, for it leads to no note of its pitch now' in told[0]
    told, _, _ = check(S, ['S'], ['bar 2 note 1 S set F5'], out); assert 'F5 (bar 1, beat 3) was read with a tie' in told[0] or 'F5 (bar 1, beat 3) stays tied' in told[0]          # in the next answer
    told, _, _ = check(S, ['S'], ['bar 1 note 2 S drop']); assert 'the tie from E5 (bar 1, beat 3) goes with that note' in told[0]
    told, _, _ = check(S, ['S'], ['bar 1 note 1 S tie', 'bar 1 note 2 S set F5']); assert 'E5 of S is not tied in the end' in told[0]
    told, _, _ = check(S, ['S'], ['bar 1 note 2 S untie', 'bar 1 note 2 S tie']); assert 'given again by another line' in told[0] and 'is tied; it goes on' in told[1]
    told, _, _ = check(SA, ['S', 'A'], ['bar 1 note 2 A set F4', 'bar 2 note 1 A set F4']); assert 'F4 (bar 1, beat 3) stays tied' in told[1] and 'tie' not in told[0].split(': ', 1)[1]

    told, _, _ = check(S, ['S'], ['bar 1 note 1 S tie', 'bar 1 note 1 S set F5', 'bar 1 note 2 S set F5']); assert told[2].endswith('F5 of S; F5 (bar 1, beat 1) stays tied to the next note') or 'F5 (bar 1, beat 1) stays tied to the next note' in told[2]
    told, _, _ = check(S, ['S'], ['bar 2 note 1 S set F5', 'bar 2 note 1 S set E5']); assert len(told) == 2 and not any('tie' in x for x in told)          # as it was: nothing to tell
    told, _, _ = check(KEYS, ['right hand', 'left hand'], ['bar 1 note 1 right hand set A5']); assert 'tie' not in told[0]          # nor of the other hand
    told, _, _ = check(KEYS, ['right hand', 'left hand'], ['bar 1 beat 3 left hand change E2 to C2', 'bar 2 note 1 left hand change E2 to C2', 'bar 1 note 1 right hand set A5']); assert 'C2 (bar 1, beat 3) stays tied' in told[1] and 'tie' not in told[2]
    told, _, _ = check(SS, ['S'], ['bar 1 note 2 S set E5']); assert told[0].endswith('becomes E5; the tie from C5 (bar 1, beat 3) goes with that note')          # the E5 keeps its own


def test_a_line_shown_names_a_beat_and_lengths_that_fit():
    p = piece(([[N(0, '1/3', 'E5'), N('1/3', '1/3', 'G5', 'E5'), N('2/3', '1/3', 'E5'), N(1, 3, 'F5')], [N(0, 4, 'F5')]], ['S'])); _, bad, _ = check(p, ['S'], ['bar 1 beat 1.3333 S E5 len 9']); assert not quoted(bad)
    _, bad, _ = check(p, ['S'], ['bar 1 beat 1.3333 S lengths 1 1']); assert quoted(bad) == ['bar 1 beat 1 S E5 len 0.16667'] or re.fullmatch(r'bar 1 beat \S+ S \S+ len \S+', quoted(bad)[0])
    p = piece(([[N(0, '4/3', 'E5'), N('4/3', '8/3', 'G5')], [N(0, 4, 'G5')]], ['S'])); _, bad, _ = check(p, ['S'], ['bar 1 note 2 S len 3']); assert quoted(bad) == ['bar 1 beat 2.33333 S tie G5']
    _, _, out = check(S, ['S'], ['bar 2 S lengths 1.5 0.5 2']); _, bad, _ = check(S, ['S'], ['bar 2 note 1 S len 1'], out); assert quoted(bad) == ['bar 2 S lengths 1 1 2']


NOTES = ('E5', 'F5', 'G5', 'D5', 'C5', 'A4', 'G4', 'E')


def a_line(r, who):
    n, at = r.randint(1, 4), r.choice(['note 1', 'note 2', 'note 3', 'beat 1', 'beat 3']); a, b = r.choice(NOTES), r.choice(NOTES); d = r.choice(['1', '2', '0.5', '1/3', '3', '4'])
    if who == 'left hand':
        a, b = (x[0] + (str(int(x[1]) - 3) if x[1:] else '') for x in (a, b))
    return r.choice([f'bar {n} {at} {who} set {a}', f'bar {n} {at} {who} change {a} to {b}', f'bar {n} {at} {who} drop', f'bar {n} {at} {who} drop {a}', f'bar {n} {at} {who} drop {a} {b}', f'bar {n} {at} {who} add {a}',
                     f'bar {n} beat {r.choice(["2", "2.5", "4"])} {who} insert {a} len {d}', f'bar {n} {at} {who} len {d}', f'bar {n} {at} {who} {a} len {d}', f'bar {n} {who} lengths {r.choice(["1 3", "3 1", "1 1 2", "2 0.5 1.5", "0.5 0.5 3", "4"])}',
                     f'bar {n} {at} {who} lengths 1 3', f'bar {n} {at} {who} tie', f'bar {n} {at} {who} tie {a}', f'bar {n} {at} {who} untie', f'bar {n} {at} {who} set {a}\nbar {n % 4 + 1} note 1 {who} set {a}'])


@pytest.mark.parametrize('kind', PIECES)
@pytest.mark.parametrize('seed', range(60))
def test_the_reply_is_what_comes(kind, seed):
    r = random.Random(f'{kind} {seed}'); p, whos = PIECES[kind]; out = {}
    for _ in range(3):
        *_, out = check(p, whos, [a_line(r, r.choice(whos)) for _ in range(r.randint(1, 3))], out)


def test_an_example_is_a_note_that_can_be_tied():
    p = piece(([[N(0, 4, 'G5', 'E5')], [N(0, 4, 'E5')]], ['S'])); told, bad, _ = say(p, 'bar 1 note 1 S tie'); assert quoted(bad) == ['bar 1 note 1 S tie E5']
    p = piece(([[N(0, 4, 'G5', 'E5')], [N(0, 4, 'F5')]], ['S'])); told, bad, _ = say(p, 'bar 1 note 1 S tie'); assert 'S has 2 notes there' in bad[0] and not quoted(bad)
    _, bad, _ = say(S, 'bar 1 beat 3 S len 3'); assert not quoted(bad) and 'it is tied to the next one already' in bad[0]
    _, bad, _ = say(T.S1, 'bar 1 beat 3 S len 3'); assert quoted(bad) == ['bar 1 beat 3 S tie E5']; _, bad, _ = say(T.S1, 'bar 2 beat 4 S len 3'); assert not quoted(bad) and 'the next bar has to begin with E5 for that' in bad[0]


def test_every_line_a_reply_shows_is_taken(drawn, capsys):  # noqa: F811
    """of the whole step: the lines in replies to every form that is shown, to what is refused, and to some that cannot be"""
    more = ['bar 12 note 3 T len 3', 'bar 12 note 3 T len 1.5', 'bar 12 note 3 T lengths 1 1 2', 'bar 12 note 3 S tie', 'bar 9 note 2 S set D4 F4', 'L1: S A', 'S sings bars 3-4 only the 2nd time', 'S sings bars 3-4 only the 1st and last time', 'bars 3-4 are the first ending',
            'tempo minim 60', 'page 2 system 2 is two systems', 'bar 12 note 3 S drop D4 B4', 'page 1 system 1 has 7 bars', 'bar 99 swap S', 'bar 3: A', 'L1: S', 'L1: T Solo', 'L1: S Solo Solo', 'tempo eighths 60', 'bar 12 is 9 beats long', 'bars 5-6 are 8 beats long', 'page 1 systems 1+2 are one system']; seen = set()
    for first, line in [*{**SHOWN, **CHINESE}.values(), *(('', x) for x in [*REFUSED, *more])]:
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
        if first:
            drawn.step(answer.main, first)
        capsys.readouterr(); drawn.mp.setattr(answer.guide, 'ask', lambda *a, **k: (_ for _ in ()).throw(OSError('no model'))); drawn.step(answer.main, line); told = capsys.readouterr().out; kept = (drawn.root / 'answers.json').read_text()
        for x in {q for q in quoted(told.split('\n')) if re.match(r'(?i)(?:bars?|pages?|repeat|tempo|leave|after|before|L\d|[ST] sings)\b.*\d', q) and q not in line}:
            (drawn.root / 'answers.json').write_text(kept); drawn.read(); capsys.readouterr(); drawn.step(answer.main, x); got = capsys.readouterr().out; seen.add(x)
            assert 'NOT ' not in got and '  nothing' not in got, (line, x, got)
    print(sorted(seen)); assert seen, seen
