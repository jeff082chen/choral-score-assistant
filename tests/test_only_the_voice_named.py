"""An answer about one note changes the voice it names and no other, where several voices share a staff (note_edits.py). (It changed the notes of all of them, and
the third note was the third of the staff.)"""
import copy, json, os, random, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, export, note_edits, questions  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402,F401
from test_sections import system  # noqa: E402

N = lambda on, dur, *ps, **k: dict(onset=str(on), dur=str(dur), rest=False, pitches=[[p[0], 0, int(p[1])] for p in ps], ties=[False] * len(ps), fermata=False, **k)
CHORD = [N(0, 1, 'F4', 'C5'), N(1, 1, 'G4', 'D5'), N(2, 2, 'A4', 'E5')]
APART = [N(0, 2, 'C5'), N(0, 1, 'F4'), N(1, 1, 'G4'), N(2, 1, 'E5'), N(2, 2, 'A4'), N(3, 1, 'D5')]          # S on 0, 2, 3; A on 0, 1, 2
GRACE = [dict(N(0, 1, 'F4', 'C5')), N(1, 1, 'G4', 'D5', grace=[['B', 0, 4]]), N(2, 2, 'A4', 'E5')]
P4 = lambda t: [t[0], 0, int(t[1])]


def build(events, *edits, voices=('S', 'A'), names=None, bar=(), **more):
    s, v = system(1, [[copy.deepcopy(events)]], [list(voices)]); s['lengths'] = ['4']; s.update(more); s['staves'][0]['bars'][0].update(bar); v['staves'][0]['edits'] = [dict(col=0, staff=0, **e) for e in edits]
    bars, per, _, _ = export.build(dict(systems=[s]), dict(voices=list(names or voices), systems=[v]), None); return bars[0], {u: ev[0] for u, ev in per.items()}


sung = lambda ev: [(str(e['onset']), str(e['dur']), sorted(p for p, _ in e['notes'])) for e in ev]


@pytest.mark.parametrize('events', [CHORD, APART, GRACE])
@pytest.mark.parametrize('voice', ['S', 'A'])
@pytest.mark.parametrize('edit', [dict(op='set', pitches=[P4('B4')]), dict(op='drop', pitches=[]), dict(op='add', pitches=[P4('B5')]), dict(op='insert', pitches=[P4('B4')], dur='1/2')])
def test_the_other_voice_keeps_all_it_has(events, voice, edit):
    was = build(events)[1]; other = {'S': 'A', 'A': 'S'}[voice]
    for on in ('0', '2'):
        bar, now = build(events, dict(edit, onset=on, voice=voice)); assert now[other] == was[other] and now[voice] != was[voice] and bar['by_hand'] == [voice] and 'by_hand_all' not in bar
        here = [p for o, _, ps in sung(now[voice]) if o == on for p in ps]; before = [p for o, _, ps in sung(was[voice]) if o == on for p in ps]; new = [export.midi_pitch(p) for p in edit['pitches']]
        assert sorted(here) == sorted({'set': new, 'drop': [], 'add': before + new, 'insert': before + new}[edit['op']])
        away = lambda ev: [x for x in sung(ev) if x[0] != on]; assert away(now[voice]) == away(was[voice])


def test_a_grace_note_goes_with_its_note_and_stays_where_the_note_is_changed():
    was = build(GRACE)[1]['S']; assert [e['grace'] for e in was if e['written'] == 1] == [True, False]
    assert not [e for e in build(GRACE, dict(op='drop', pitches=[], onset='1', voice='S'))[1]['S'] if e['written'] == 1]
    now = [e for e in build(GRACE, dict(op='set', pitches=[P4('B5')], onset='1', voice='S'))[1]['S'] if e['written'] == 1]; assert [e['grace'] for e in now] == [True, False] and now[1]['notes'] == [(83, False)]


def test_a_named_note_of_two_is_changed_and_the_other_stays():
    three = [N(0, 4, 'F4', 'A4', 'C5')]; was = build(three)[1]; both = [v for v in 'SA' if 69 in [p for _, _, ps in sung(was[v]) for p in ps]]; assert both
    for v in both:
        now = build(three, dict(op='set', of=P4('A4'), pitches=[P4('G4')], onset='0', voice=v))[1]; rest = [p for p in sung(was[v])[0][2] if p != 69]
        assert sung(now[v]) == [('0', '4', sorted(rest + [67]))] and all(now[x] == was[x] for x in 'SA' if x != v)
        gone = build(three, dict(op='drop', of=P4('A4'), pitches=[], onset='0', voice=v))[1]; assert sung(gone[v]) == [('0', '4', rest)] and all(gone[x] == was[x] for x in 'SA' if x != v)


def test_a_voice_with_two_events_at_one_moment():
    """S has the C5 and, for no one knows whose it is, the A4 between"""
    three = [N(0, 1, 'C5'), N(0, 2, 'A4'), N(0, 1, 'F4')]; was = build(three)[1]['S']; assert sung(was) == [('0', '1', [72]), ('0', '2', [69])] and was[1]['unsure'] == {69}
    do = lambda **e: sung(build(three, dict(dict(onset='0', voice='S', pitches=[]), **e))[1]['S'])
    assert do(op='set', pitches=[P4('B4')]) == [('0', '1', [71])] and do(op='drop') == [] and do(op='add', pitches=[P4('B4')]) == [('0', '1', [71, 72]), ('0', '2', [69])]
    assert do(op='set', of=P4('A4'), pitches=[P4('G4')]) == [('0', '1', [72]), ('0', '2', [67])] and do(op='drop', of=P4('C5')) == [('0', '2', [69])]
    now = build(three, dict(op='set', of=P4('A4'), pitches=[P4('G4')], onset='0', voice='S'))[1]['S']; assert not any(e['unsure'] for e in now)


@pytest.mark.parametrize('new, hand', [(['C5', 'B4'], {71}), (['B4', 'G4'], set()), (['B4'], set())])
def test_what_came_beside_a_read_note_is_marked_as_on_a_staff_of_one_voice(new, hand):
    x = dict(op='set', pitches=[P4(p) for p in new], onset='0', voice='S'); assert build(CHORD, x)[1]['S'][0]['hand'] == hand
    assert build([N(0, 1, 'C5')], x, voices=['S'])[1]['S'][0]['hand'] == hand


def test_a_note_put_in_ends_with_a_bar_whose_length_was_given():
    x = dict(op='insert', pitches=[P4('B4')], onset='3', dur='2', voice='S'); last = lambda **k: sung(build(CHORD, x, **k)[1]['S'])[-1]; assert last() == ('3', '2', [71]) and last(length_by={0: 'answer'}) == ('3', '1', [71])


def test_cross_heads_stay_without_pitch():
    x = dict(op='set', pitches=[P4('B4')], onset='0', voice='S'); assert build(CHORD, x, bar=dict(unpitched=True))[1]['S'][0]['notes'] == [(export.UNPITCHED, False)]


def test_one_note_of_a_chord_of_one_voice():
    do = lambda **e: sung(build(CHORD, dict(dict(onset='0', voice='S', of=P4('F4'), pitches=[]), **e), voices=['S'])[1]['S'])
    assert do(op='set', pitches=[P4('E4')])[0] == ('0', '1', [64, 72]) and do(op='drop')[0] == ('0', '1', [72]) and do(op='drop', of=P4('B4'))[0] == ('0', '1', [65, 72])
    assert sung(build([N(0, 1, 'F4')], dict(op='drop', of=P4('F4'), pitches=[], onset='0'), voices=['S'])[1]['S']) == []


def test_an_answer_kept_without_its_voice_does_what_it_did_and_is_told_of():
    old = dict(op='set', pitches=[P4('B4')], onset='0'); bar, now = build(CHORD, old); assert sung(now['S'])[0] == sung(now['A'])[0] == ('0', '1', [71])
    assert bar['by_hand'] == ['S', 'A'] and bar['by_hand_all'] == [dict(voices=['S', 'A'], onset=F(0), op='set')]
    assert 'by_hand_all' not in build(CHORD, old, voices=['S'])[0]          # a staff of one voice: there is nothing to say


def test_on_a_staff_of_one_voice_the_voice_makes_no_difference():
    r = random.Random(3)
    for _ in range(300):
        ev = r.choice([CHORD, APART, GRACE]); x = dict(op=r.choice(['set', 'drop', 'add', 'insert']), onset=str(r.randrange(4)), pitches=[P4(r.choice('CDEFGAB') + r.choice('45'))], dur='1')
        assert build(ev, x, voices=['S']) == build(ev, dict(x, voice='S'), voices=['S'])


def test_the_parts_of_a_section_sing_what_it_sings():
    names = ('S', 'A', 'A1', 'A2'); now = build(CHORD, dict(op='set', pitches=[P4('B4')], onset='0', voice='A'), names=names)[1]; was = build(CHORD, names=names)[1]
    assert now['A1'] == now['A2'] == now['A'] != was['A'] and now['S'] == was['S']


def test_what_is_kept_is_read_back():
    ok = lambda e: answer_form.split(dict(notes={'p1.s0.b0@0': [dict(dict(staff=0, op='set', pitches=[['G', 0, 4]]), **e)]}))[1]
    assert not ok({}) and not ok(dict(voice='A', of=['E', 0, 4])) and ok(dict(voice=3)) and ok(dict(of=['E', 0]))


@pytest.mark.parametrize('new, to, want', [('G', 'E4', 'G4'), ('B', 'C4', 'B3'), ('C', 'B4', 'C5'), ('E', 'E3', 'E3')])
def test_a_note_without_its_octave_is_the_nearest(new, to, want):
    assert note_edits.nearest([new, 0, None], P4(to)) == P4(want)


def test_two_as_near_are_none():
    assert note_edits.nearest(['F', 1, None], P4('C4')) is None


@pytest.fixture
def say(drawn, capsys):          # noqa: F811
    """the piece with S and A on its upper staves, T and B on the lower ones: S and A in chords, of T and B one note that both sing"""
    def f(*lines):
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'L1: S+A, T+B'); drawn.read(); before = drawn.files()
        capsys.readouterr()
        for x in lines:
            drawn.step(answer.main, x)
        told = capsys.readouterr().out; after = drawn.files(); return told, {k for k in after.keys() | before.keys() if after.get(k) != before.get(k)}, json.loads((drawn.root / 'answers.json').read_text()).get('notes')
    return f


@pytest.mark.parametrize('voice, other', [('S', 'A'), ('A', 'S'), ('T', 'B')])
@pytest.mark.parametrize('what', ['set G5', 'drop', 'add C6'])
def test_only_its_own_files_change(say, voice, other, what):
    told, files, kept = say(f'bar 12 note 3 {voice} {what}'); assert 'NOT ' not in told and f' of {voice}' in told and f'; {other} keeps ' in told, told
    assert f'{voice}.mid' in files and f'{other}.mid' not in files and not [f for f in files if f[0] in {'S': 'A', 'A': 'S', 'T': 'B'}[voice] and 'guide' not in f and not f.startswith('all')]
    (e,), = kept.values(); assert e['voice'] == voice


def test_the_reply_names_the_note_and_a_wrong_name_is_refused_with_what_is_there(say):
    told = say('bar 12 note 3 S set G5')[0]; line = next(l for l in told.split('\n') if 'becomes' in l); was = line.split('beat 3: ')[1].split(' of S')[0]; low = line.split('A keeps ')[1]
    told, files, kept = say(f'bar 12 note 3 A change {was} to G4'); assert f'A has no {was}. The program reads there on staff 1: {was} (S), {low} (A)' in told and not files and not kept
    told, files, _ = say(f'bar 12 note 3 A change {low} to {"CDEFGABC"["CDEFGAB".index(low[0]) + 1]}'); assert f'{low} of A becomes' in told and f'S keeps {was}' in told and 'A.mid' in files
    assert 'S has 4 notes there, not 9' in say('bar 12 note 9 S drop')[0] and 'has no note that begins there' in say('bar 12 beat 1.5 S drop')[0]


def test_a_note_of_two_voices_is_changed_for_the_one_named(say):
    told, files, _ = say('bar 12 note 3 T change D3 to E3'); assert 'D3 of T becomes E3; B keeps D3' in told and 'T.mid' in files and 'B.mid' not in files


@pytest.mark.parametrize('line, then, gone', [('bar 12 note 3 T change D3 to E3', 'bar 12 beat 3 B set E3', None), ('bar 12 note 3 T set E3', 'bar 12 beat 3 B set E3', None), ('bar 12 note 3 T set E3 G3', 'bar 12 beat 3 B set E3 G3', None), ('bar 12 note 3 T drop', 'bar 12 beat 3 B drop', 50)])
def test_where_two_voices_have_the_same_note_the_reply_says_how_to_change_the_other_too(say, line, then, gone):
    told, files, _ = say(line); assert f'; B keeps D3 (to change it for B too, say "{then}")' in told and 'B.mid' not in files
    both, files, kept = say(line, then); assert 'NOT ' not in both and {'T.mid', 'B.mid'} <= files and [e['voice'] for e in list(kept.values())[0]] == ['T', 'B'] and 'too, say' not in both.split('of B', 1)[1]


def test_the_line_for_the_other_voice_names_the_note_where_it_has_more_and_there_is_none_where_it_has_another(say):
    told = say('bar 12 note 3 B set D3 A3', 'bar 12 note 3 T set E3')[0]; assert '(to change it for B too, say "bar 12 beat 3 B change D3 to E3")' in told
    told = say('bar 12 note 3 B set D3 A3', 'bar 12 note 3 T drop')[0]; assert '(to change it for B too, say "bar 12 beat 3 B drop D3")' in told
    for x in ('bar 12 note 3 S set G5', 'bar 12 note 3 S drop', 'bar 12 note 3 T add E3', 'bar 12 note 3 T len 1/2'):
        told = say(x)[0]; assert 'keeps' in told and 'too, say' not in told
    assert 'too, say' not in say('bar 12 note 3 B set D3 A3', 'bar 12 note 3 T set E3 G3')[0].split('of T')[-1]
    assert 'too, say' not in say('bar 12 note 3 B set A3 D3', 'bar 12 note 3 T set A3', 'bar 12 note 3 B set E3')[0].split('of B becomes E3')[1]          # two notes become one: that is not one change of a note both have


def test_no_line_for_the_other_voice_where_it_is_not_certain_that_the_note_is_its_own_or_it_is_read_twice(say, monkeypatch):
    of = note_edits.Heard.of
    for other in (lambda got: [(w, p, False) for w, p, _ in got], lambda got: got + got):
        monkeypatch.setattr(note_edits.Heard, 'of', lambda self, voice, *a: (other if voice == 'B' else list)(of(self, voice, *a))); told = say('bar 12 note 3 T set E3')[0]; assert 'B keeps D3' in told and 'too, say' not in told


@pytest.mark.parametrize('line, why', [('bar 12 note 3 S change to G4', 'NOT '), ('bar 12 note 3 S change', 'NOT '), ('bar 12 note 3 S drop C5 A4', 'one note at a time'), ('bar 12 note 3 T change D3 to D3', 'has D3 there already'), ('bar 12 note 3 T change D3 to G#', 'with its octave')])
def test_what_cannot_be_done_is_said(say, line, why, monkeypatch):
    monkeypatch.setattr(answer.guide, 'ask', lambda *a, **k: (_ for _ in ()).throw(ConnectionRefusedError())); told, files, kept = say(line); assert why in told and not files and not kept, told


def test_a_note_is_counted_among_those_that_were_read_whatever_was_said_before(say):
    kept = say('bar 12 note 2 S drop', 'bar 12 note 3 S set G5')[2]; assert sorted(k.split('@')[1] for k in kept) == ['1', '2']


def test_the_name_of_a_note_tells_two_apart(say):
    told, files, kept = say('bar 12 note 3 S set G5 G4; bar 12 note 3 S change G to A'); assert 'S has more than one G.' in told and 'becomes A' not in told
    told, files, kept = say('bar 12 note 3 S set G5 G4; bar 12 note 3 S change G5 to A'); assert 'G5 of S becomes A5' in told and list(kept.values())[0][1]['of'] == ['G', 0, 5] and 'NOT ' not in told


def test_where_it_is_not_certain_whose_a_note_is_it_has_to_be_named(say, monkeypatch):
    of = note_edits.Heard.of; monkeypatch.setattr(note_edits.Heard, 'of', lambda *a: [(w, p, False) for w, p, _ in of(*a)])
    for what, how in (('set G5', 'change G4 to G5'), ('drop', 'drop G4')):
        told, files, _ = say(f'bar 12 note 3 S {what}'); assert not files and 'not certain which of the notes S sings' in told and f'"bar 12 beat 3 S {how}"' in told and '(S, not certain whose)' in told
        told, files, _ = say(f'bar 12 beat 3 S {how}'); assert 'NOT ' not in told and 'S.mid' in files and 'A.mid' not in files          # the line it offers is taken
    assert 'NOT ' not in say('bar 12 note 3 S add C6')[0]


def test_a_name_of_two_voices_of_the_staff_is_asked_back(drawn, capsys):          # noqa: F811
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'L1: S1+S2, B'); drawn.read(); capsys.readouterr(); drawn.step(answer.main, 'bar 12 note 3 S set G5')
    assert 'staff 1 holds S1 and S2: please say which of them' in capsys.readouterr().out


def test_the_report_tells_of_an_answer_from_before_until_it_is_given_again(say, drawn, capsys):          # noqa: F811
    import review, run
    a = drawn.root / 'answers.json'; say('bar 12 note 3 S set G5'); d = json.loads(a.read_text())
    def told():
        drawn.known.clear(); drawn.files(); drawn.mp.setattr(sys, 'argv', ['x', str(drawn.root)]); review.main(); run.report(str(drawn.root)); capsys.readouterr()
        return (drawn.root / 'out' / 'report.md').read_text(), [x['by_hand'] for x in json.loads((drawn.root / 'out' / 'review' / 'review.json').read_text())['items'] if x.get('by_hand')]
    text, by = told(); assert 'These answers are from before' not in text and '- bar 12 (page 2): S\n' in text and by == [[dict(op='set', at_beat='3', notes=[['G', 0, 5]], length=None, voice='S')]]
    for (e,) in d['notes'].values():
        e.pop('voice')
    a.write_text(json.dumps(d)); text, by = told(); assert 'These answers are from before' in text and '- bar 12 (page 2), beat 3: S and A\n' in text and '- bar 12 (page 2): S, A\n' in text and 'voice' not in by[0][0]
    drawn.step(answer.main, 'bar 12 note 3 S change C4 to G5'); out = capsys.readouterr().out; assert 'S has no C4. ' in out and 'G4 (S), D4 (A)' in out and json.loads(a.read_text())['notes'] == d['notes']         # refused: what was there stands
    drawn.step(answer.main, 'bar 12 note 3 S set G5'); out = capsys.readouterr().out; assert 'G4 of S becomes G5; A keeps D4. What an earlier answer changed there for S and A together no longer holds' in out
    assert 'These answers are from before' not in told()[0]


def test_a_staff_of_one_voice_is_listed_as_ever(drawn, capsys):          # noqa: F811
    import review
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'bar 12 note 3 T set G4'); drawn.known.clear(); drawn.files(); drawn.mp.setattr(sys, 'argv', ['x', str(drawn.root)]); review.main()
    assert [x['by_hand'] for x in json.loads((drawn.root / 'out' / 'review' / 'review.json').read_text())['items'] if x.get('by_hand')] == [[dict(op='set', at_beat='3', notes=[['G', 0, 4]], length=None)]]
