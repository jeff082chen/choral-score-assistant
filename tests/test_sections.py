"""a voice and its numbered parts are one section (export.sections, export.build)"""
import os, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import export


def note(step, octave, onset='0'):
    return dict(onset=onset, dur='1', rest=False, pitches=[[step, 0, octave]], ties=[False])


def system(page, bars_by_staff, names):
    ncol = len(bars_by_staff[0])
    fused = dict(page=page, system=0, ncol=ncol, lengths=['1'] * ncol, repeats=[[0, 0]] * ncol,
                 staves=[dict(bars=[dict(events=b) for b in bars]) for bars in bars_by_staff])
    voices = dict(page=page, system=0, evidence={}, staves=[dict(role='voice', voices=n) for n in names])
    return fused, voices


def test_sections():
    assert export.sections(['S', 'T', 'B', 'B1', 'B2', 'Bar']) == ({'B': ['B1', 'B2']}, {'B1': 'B', 'B2': 'B'})


def test_a_part_sings_what_is_written_for_its_section_and_the_section_holds_its_parts():
    two = dict(note('C', 3), pitches=[['C', 3 - 0, 3], ['E', 0, 3]], ties=[False, False])
    a = system(1, [[[note('G', 3)]], [[note('C', 3)]]], [['B1'], ['B2']])        # the parts on a staff each
    b = system(2, [[[two]]], [['B']])                                              # the section on one staff, divided
    fused = dict(systems=[a[0], b[0]]); voices = dict(voices=['B', 'B1', 'B2'], systems=[a[1], b[1]])
    _, per, _, _ = export.build(fused, voices, None)
    pitches = lambda v, bar: sorted(n for e in per[v][bar] for n, _ in e['notes'])
    assert pitches('B', 0) == sorted(pitches('B1', 0) + pitches('B2', 0))          # the section holds its parts
    assert len(pitches('B1', 1)) == 1 and len(pitches('B2', 1)) == 1               # the divided section: one note each
    assert pitches('B1', 1)[0] > pitches('B2', 1)[0]                               # the first part the upper one


def test_a_voice_beside_a_numbered_one_is_not_its_section():
    a = system(1, [[[note('G', 4)]], [[note('E', 4)]]], [['S'], ['S2']])
    fused = dict(systems=[a[0]]); voices = dict(voices=['S', 'S2'], systems=[a[1]])
    _, per, _, _ = export.build(fused, voices, None)
    assert len(per['S'][0]) == 1 and len(per['S2'][0]) == 1


def test_a_voice_that_divides_in_three_gets_three_lines():
    notes = [(i, 1, p) for i in range(4) for p in (60, 64, 67)] + [(4, 1, 62)]
    lines = export.split_divisi(notes)
    assert [[p for _, _, p in l] for l in lines] == [[60 + 7] * 4 + [62], [64] * 4 + [62], [60] * 4 + [62]]
    assert export.line_names('B1', 3) == ['B1-div1', 'B1-div2', 'B1-div3'] and export.line_names('B', 2) == ['B-upper', 'B-lower']


def test_voices_that_share_a_staff_cross_where_the_user_says_so():
    two = dict(note('C', 3), pitches=[['C', 0, 3], ['E', 0, 3]], ties=[False, False])
    f, v = system(1, [[[two], [two]]], [['T', 'B']])
    v['staves'][0]['swaps'] = [dict(col=1, onset='0', voice='staff:0')]
    _, per, _, _ = export.build(dict(systems=[f]), dict(voices=['T', 'B'], systems=[v]), None)
    top = lambda name, bar: per[name][bar][0]['notes'][0][0]
    assert top('T', 0) > top('B', 0) and top('T', 1) < top('B', 1)


def test_a_staff_changes_voices_from_a_note_of_a_bar():
    f, v = system(1, [[[note('C', 3, '0'), note('D', 3, '1')]]], [['T']])
    v['staves'][0]['changes'] = [dict(col=0, onset='1', role='voice', voices=['B'])]
    _, per, _, _ = export.build(dict(systems=[f]), dict(voices=['T', 'B'], systems=[v]), None)
    assert [len(per['T'][0]), len(per['B'][0])] == [1, 1] and per['B'][0][0]['onset'] == 1


def test_lines_of_different_rhythm_on_a_shared_staff():
    # the upper voice holds a whole note while the lower one sings four quarters
    held = dict(note('C', 5, '0'), dur='4')
    low = [note(p, 4, str(i)) for i, p in enumerate('AGFE')]
    f, v = system(1, [[[held] + low]], [['S', 'A']])
    _, per, _, _ = export.build(dict(systems=[f]), dict(voices=['S', 'A'], systems=[v]), None)
    assert len(per['S'][0]) == 1 and len(per['A'][0]) == 4


def test_divisi_lines_of_different_rhythm():
    notes = []
    for bar in range(4):                                   # (start, duration, pitch)
        notes.append((F(4 * bar), F(4), 72))
        notes += [(F(4 * bar + i), F(1), 60 + i) for i in range(4)]
    up, low = export.split_divisi(notes)
    assert [n[2] for n in up] == [72] * 4 and len(low) == 16


def test_a_bar_of_odd_length_is_reported():
    bars = [dict(L=F(4), page=1), dict(L=F(13, 3), page=1), dict(L=F(4), page=2)]
    per = dict(S=[[], [], [dict(onset=F(3), dur=F(2), notes=[(60, False)], staff=0, spell={60: ['C', 0, 4]})]])
    found = export.odd_lengths(bars, per)
    assert [x['bar'] for x in found] == [2, 3]


def test_time_signature_follows_the_length_of_the_bar():
    system = dict(metre_a=[[4, 4], [6, 8], None], metre_h=[[4, 4], [3, 4], [3, 4]], lengths=['7/2', '3', '3'])
    seen = export.metres_read([system])
    assert export.metre_of(system, 0, F(7, 2), seen) == (7, 8)     # the signature read does not fit the bar
    assert export.metre_of(system, 1, F(3), seen) == (6, 8)
    assert export.metre_of(system, 2, F(3), seen) == (6, 8)        # as the bars of that length read in print


def test_each_line_of_a_divided_voice_is_one_line():
    # the upper line holds a long note, the lower rests and enters under it; then both move together
    notes = [(F(0), F(4), 72), (F(1), F(1), 64), (F(2), F(2), 65), (F(4), F(2), 71), (F(4), F(2), 67), (F(6), F(2), 69)]
    upper, lower = export.lines_of(notes, 2)
    assert upper == [(F(0), F(4), 72), (F(4), F(2), 71), (F(6), F(2), 69)]
    assert lower == [(F(1), F(1), 64), (F(2), F(2), 65), (F(4), F(2), 67), (F(6), F(2), 69)]
    assert not export.overlaps(upper) and not export.overlaps(lower)


def test_one_chord_both_engines_read_divides_the_voice():
    notes = [(F(i), F(1), 60) for i in range(100)] + [(F(100), F(1), 60), (F(100), F(1), 64)]
    assert export.split_divisi(notes) is None
    assert len(export.split_divisi(notes, sure={F(100)})) == 2


def test_notes_written_by_hand():
    ev = [dict(onset='0', dur='2', rest=False, pitches=[('C', 0, 5)], ties=[False]),
          dict(onset='2', dur='2', rest=False, pitches=[('D', 0, 5)], ties=[False])]
    assert export.by_hand(ev, []) is ev
    out = export.by_hand(ev, [dict(onset='0', op='add', pitches=[['A', 0, 4]]), dict(onset='2', op='set', pitches=[['B', -1, 4]]),
                              dict(onset='3', op='insert', pitches=[['G', 0, 4]], dur='1')])
    assert [(e['onset'], [tuple(p) for p in e['pitches']]) for e in out] == \
        [('0', [('C', 0, 5), ('A', 0, 4)]), ('2', [('B', -1, 4)]), ('3', [('G', 0, 4)])]
    assert ev[0]['pitches'] == [('C', 0, 5)]
    assert len(export.by_hand(ev, [dict(onset='2', op='drop')])) == 1


def key_system(*staves):
    """staves: (staff key, [bar keys or None]) with a note in every bar"""
    note = [dict(onset='0', dur='1', rest=False, pitches=[('C', 0, 5)], ties=[False])]
    return dict(ncol=len(staves[0][1]), staves=[dict(clef=['G', 2, 0], key=k, role='voice',
                                                      bars=[dict(events=note, **({} if b is None else dict(key=b))) for b in bs])
                                                 for k, bs in staves])


def test_the_key_is_the_one_fuse_decided_bar_by_bar():
    # a change from the third bar of the first system, kept in the next; a key that lasts one system is no noise
    systems = [key_system((-1, [None, None, 0, 0]), (-1, [None, None, 0, 0])),
               key_system((0, [None, None]), (0, [None, None])),
               key_system((2, [None]), (2, [None])),
               key_system((0, [None, None]), (0, [None, None]))]
    assert export.keys_read(systems) == [[-1, -1, 0, 0], [0, 0], [2], [0, 0]]


def test_a_system_without_notes_keeps_the_key_before_it():
    rests = dict(ncol=2, staves=[dict(clef=['G', 2, 0], key=0, role='voice', bars=[dict(events=[dict(onset='0', dur='1', rest=True, pitches=[])])] * 2)])
    systems = [rests, key_system((-2, [None, None])), key_system((0, [None, 1])), rests]
    # before the first system with notes: its key; after it: the key of the bar before, not the piece's first
    assert export.keys_read(systems) == [[-2, -2], [-2, -2], [0, 1], [1, 1]]


def test_a_transposing_staff_does_not_outvote_the_others():
    systems = [key_system((-1, [None]), (-1, [None]), (1, [None]))]
    assert export.keys_read(systems) == [[-1]]


def test_file_of_all_voices_holds_every_line_once():
    names = ['S', 'A', 'T', 'B', 'B1', 'B2', 'S-upper', 'S-lower']
    got = export.single_lines(names[:6], {'B': ['B1', 'B2']}, {'S-upper': 'S', 'S-lower': 'S'})
    assert got == ['S-upper', 'S-lower', 'A', 'T', 'B1', 'B2']       # not S beside its lines, not B beside its parts


def test_score_bar_fills_its_length_and_keeps_note_names():
    import notation as score, re
    ev = [dict(onset=F(0), dur=F(3, 2), notes=[(61, False)], spell={61: ('D', -1, 4)}, fermata=False, grace=False),
          dict(onset=F(3, 2), dur=F(1, 2), notes=[(60, True)], spell={60: ('C', 0, 4)}, fermata=False, grace=False),
          dict(onset=F(2), dur=F(2, 3), notes=[(60, False)], spell={60: ('C', 0, 4)}, fermata=False, grace=False)]
    x = ''.join(score.bar_xml(ev, F(4), dict(ties={}), F(0)))
    assert '<step>D</step><alter>-1</alter><octave>4</octave>' in x and '<type>quarter</type><dot/>' in x
    assert '<tie type="start"/>' in x and '<tie type="stop"/>' in x and '<actual-notes>3</actual-notes>' in x
    assert sum(int(d) for d in re.findall(r'<duration>(\d+)</duration>', x)) == 4 * score.DIV
    assert score.pieces(F(5, 2)) == [(F(2), 'half', 0, None), (F(1, 2), 'eighth', 0, None)]


def test_a_late_metronome_mark_is_a_change_not_the_opening_tempo():
    bars = [dict(L=F(4), page=1, system=0)] * 2 + [dict(L=F(4), page=2, system=0)] * 2
    prof, base, source = export.tempo_profile(bars, {2: [dict(kind='mark', bpm=112.5)]}, None)
    assert base == 90 and [p[0][1] for p in prof] == [90, 90, 112.5, 112.5] and 'bar 3' in source
    prof, base, source = export.tempo_profile(bars, {1: [dict(kind='mark', bpm=60.0)]}, None)
    assert base == 60 and [p[0][1] for p in prof] == [60, 60, 60, 60]


def test_a_tempo_that_is_given_is_that_of_the_beginning_alone():
    bars = [dict(L=F(4), page=1, system=0)] * 2 + [dict(L=F(4), page=2, system=0)] * 3
    mark = lambda n, **k: dict(kind='mark', bpm=float(n), printed=n, **k); play = lambda marks: [p[0][1] for p in export.tempo_profile(bars, marks, 60)[0]]
    assert play({2: [mark(52)]}) == [60, 60, 52, 52, 52]                                      # none at the beginning: what is printed later is played as printed
    assert play({0: [mark(80)], 3: [mark(100)]}) == [60, 60, 60, 100, 100]                    # the mark of the beginning gives way, no later one does
    assert play({0: [mark(80)], 1: [mark(80)]}) == [60, 80, 80, 80, 80]                       # also a second one in the first system
    assert play({1: [dict(kind='meno mosso')], 2: [dict(kind='a tempo')]})[2:] == [60, 60, 60] and play({0: [mark(80)], 2: [dict(kind='a tempo')]}) == [60] * 5
    marks = {0: [mark(80, unit_unsure=True)], 3: [mark(100, unit_unsure=True)]}
    assert [x['bar'] for x in export.unsure_units(bars, marks, 60)] == [4] and [x['bar'] for x in export.unsure_units(bars, marks)] == [1, 4]
    late = {3: [mark(100, unit_unsure=True)]}; assert [x['bar'] for x in export.unsure_units(bars, late, 60)] == [4]


def _bar(*durs):
    t = F(0); ev = []
    for d in durs:
        ev.append(dict(onset=str(t), dur=str(F(d)), rest=False, pitches=[('C', 0, 4)])); t += F(d)
    return dict(a=ev, h=ev, events=ev)


def _system(lengths, staves, metre=None, **more):
    n = len(lengths)
    return dict(page=1, system=0, ncol=n, lengths=[str(F(x)) for x in lengths], metre_a=[metre] * n, metre_h=[None] * n,
                staves=[dict(bars=b) for b in staves], **more)


def test_doubtful_bar_lengths():
    why = lambda s: {x['bar']: x['why'] for x in export.doubtful_lengths(dict(systems=[s]))}
    one = lambda L: dict(a=None, h=_bar(L)['h'], events=[])
    # a bar unlike the others that one engine alone reads so is in doubt; two such bars in a row are a change of metre
    assert list(why(_system([4, 4, 3, 4], [[_bar(4), _bar(4), one(3), _bar(4)]]))) == [3]
    assert why(_system([4, 4, 3, 3], [[_bar(4), _bar(4), one(3), one(3)]])) == {}
    # twice the time signature read there: a bar line may have been missed
    assert 'bar line' in why(_system([4, 8, 4], [[_bar(4), _bar(4, 4), _bar(4)]], metre=[4, 4]))[2]
    # more parts fill another length than fill the bar's own
    got = why(_system([4, 4], [[_bar(4), _bar(4)], [_bar(4), _bar(3)], [_bar(4), _bar(3)]], metre=[4, 4]))
    assert 'parts fill 3' in got[2]
    # every part rests and the length was taken from elsewhere (fuse: rest_lengths)
    rest = dict(a=[], h=[], events=[])
    assert 'rest in every part' in why(_system([3, 4], [[rest, _bar(4)]], rest_lengths=[0]))[1]
    assert why(_system([4, 4], [[rest, _bar(4)]], metre=[4, 4], rest_lengths=[0])) == {}     # the next bar bears it out
    # beside a bar in doubt, in a system of three lengths: the bars no time signature explains are in doubt with it
    assert list(why(_system([4, 8, 3, 3, 4], [[_bar(4), _bar(4, 4), one(3), one(3), _bar(4)]], metre=[4, 4]))) == [2, 3, 4]
    assert list(why(_system([4, 8, 4, 4, 4], [[_bar(4), _bar(4, 4), _bar(4), _bar(4), _bar(4)]], metre=[4, 4]))) == [2]     # two lengths only


def _question_job(tmp_path, tempos=(), flags=()):
    """a piece of one system on one page, as the steps before questions.py leave it"""
    import json, cv2, numpy as np
    work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True)
    cv2.imwrite(str(work / 'pages' / 'p-001.png'), np.full((900, 1200), 255, np.uint8))
    staff = lambda top: dict(staff=0, top=top, bottom=top + 40, spacing=10, bars=[dict(events=[], L='4')])
    role = lambda v: dict(role='voice', voices=[v], name=v)
    fused = dict(pages=[1], systems=[dict(page=1, system=0, ncol=1, lengths=['4'], staves=[staff(400), staff(520)], conflicts=[])])
    voices = dict(voices=['S', 'A'], tempos=list(tempos), flags=list(flags),
                  systems=[dict(page=1, system=0, staves=[role('S'), role('A')])])
    json.dump(fused, open(work / 'fused.json', 'w')); json.dump(voices, open(work / 'voices.json', 'w'))
    json.dump(dict(pdf='x.pdf', source=dict(kind='pdf'), work='work'), open(tmp_path / 'job.json', 'w'))
    return str(tmp_path / 'job.json')


def _ask(job, tmp_path, monkeypatch):
    """runs the questions step as run.py does -> (exit code, questions.md, questions.json)"""
    import json, pytest, questions
    monkeypatch.setattr('sys.argv', ['questions.py', job, '--out', str(tmp_path / 'out')])
    with pytest.raises(SystemExit) as stop:
        questions.main()
    return stop.value.code, open(tmp_path / 'out' / 'questions.md').read(), json.load(open(tmp_path / 'work' / 'questions.json'))


def test_questions_step_runs_for_a_piece_with_no_tempo_number(tmp_path, monkeypatch):
    code, md, qs = _ask(_question_job(tmp_path), tmp_path, monkeypatch)
    assert code == 3 and [q['kind'] for q in qs] == ['tempo']
    assert 'tempo: page 1, system 1' in md and 'tempo quarter = N' in md and 'no answer is needed' in md
    assert (tmp_path / 'out' / 'questions' / 'q1.png').exists()


def test_questions_step_writes_every_kind_of_question(tmp_path, monkeypatch):
    flag = dict(system=0, page=1, note='two staves without names', uncertain=True)
    code, md, qs = _ask(_question_job(tmp_path, flags=[flag]), tmp_path, monkeypatch)
    assert code == 3 and {q['kind'] for q in qs} == {'layout', 'tempo'}
    assert 'staves are taken like this: 1 S, 2 A.' in ' '.join(md.split()) and '\nL1: 1=?, 2=?\n' in md
    # every kind a question can have gets its lines without a field it does not carry
    import questions
    s = dict(page=1, system=0)
    for q in (dict(kind='percussion'), dict(kind='no words', voice='S', bars=[[1, 2]], staff=0, number=1),
              dict(kind='names', layout='v v'), dict(kind='layout', layout='v v'), dict(kind='one staff', page=1, count=(1, 2), usual=None, fills=False), dict(kind='set aside', slot='p1.s1', aside=dict(page=1, system=1, ncol=1, staves=[dict(holds=['x'])]))):
        got = questions.asked_as(dict(q, note='what was read'), s, {'v v': 'L1'}); assert got['ask'].endswith('?') and got['here'] and got['filling']


def test_no_tempo_question_when_a_number_stands_over_the_first_system(tmp_path, monkeypatch):
    code, md, qs = _ask(_question_job(tmp_path, tempos=[[1, 0, 0, 96]]), tmp_path, monkeypatch)
    assert code == 0 and qs == [] and 'Nothing to ask' in md


def test_systems_the_user_says_are_one_are_put_together():
    import fuse
    # scores 007, page 5, as the image shows it: the lower staff of the piano is cut off from each of its systems
    groups = [[0, 1, 2, 3, 4], [5], [6, 7, 8, 9, 10], [11]]
    sts = [dict(lines=[100 * k + 10 * i for i in range(5)], spacing=10) for k in range(12)]
    told = lambda *said: fuse.joins_of(dict(joins=list(said)), 5)
    assert fuse.hand_joined(groups, (), sts, sts) == (groups, [0, 1, 2, 3], [1, 1, 1, 1])
    assert fuse.hand_joined(groups, told('p5.st0-5', 'p5.st6-11'), sts, sts) == ([[0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10, 11]], [0, 2], [2, 2])
    assert fuse.hand_joined(groups, told('p5.st0-5'), sts, sts) == ([[0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10], [11]], [0, 2, 3], [2, 1, 1])
    assert told('p5.st0-5', 'p5.st6-11', 'p6.st1-2') == [('p5.st0-5', 0, 5), ('p5.st6-11', 6, 11)]
    assert fuse.joins_of({}, 5) == []


def _cut_systems(joined=False):
    staff = lambda k: dict(staff=k, top=100 * k, bottom=100 * k + 40, spacing=10, bars=[dict(events=[], L='4')])
    system = lambda si, ks, **more: dict(page=5, system=si, ncol=1, lengths=['4'], staves=[staff(k) for k in ks], conflicts=[], **more)
    if joined:
        return [system(0, range(6), group=0, joined_by_hand=2), system(1, range(6, 11), group=2), system(2, [11], group=3)]
    return [system(0, range(5), group=0), system(1, [5], group=1), system(2, range(6, 11), group=2), system(3, [11], group=3)]


TOPS = {5: [100 * k for k in range(12)]}       # the top line of each staff the image detector found on page 5


def test_an_answer_names_two_systems_that_are_one():
    import answer
    out = dict(systems={'p5.s1': dict(staves=['piano']), 'p4.s0': dict(staves=[None, 'A'])}, swaps={'p5.s2.b0': ['voice:S']})
    told, bad, rest = answer.joined_systems('page 5 systems 1+2 are one system. tempo 72', dict(systems=_cut_systems()), out, TOPS)
    assert out['joins'] == ['p5.st0-5'] and not bad and rest.split() == ['.', 'tempo', '72']
    assert out['systems'] == {'p5.s1': dict(staves=['piano']), 'p4.s0': dict(staves=[None, 'A'])} and out['swaps'] == {'p5.s2.b0': ['voice:S']}          # they go with their bars (places.py)
    # after the first two are one, "systems 2+3" are the image's third and fourth: the answer is kept by their staves
    told, bad, _ = answer.joined_systems('第 5 頁第 2、3 系統是同一個系統', dict(systems=_cut_systems(joined=True)), out, TOPS)
    assert out['joins'] == ['p5.st0-5', 'p5.st6-11'] and not bad
    for said in ('page 5 systems 1+3 are one system', 'page 5 systems 4+5 are one system', 'p9 s1+2: one system'):
        out = {}
        told, bad, _ = answer.joined_systems(said, dict(systems=_cut_systems()), out, TOPS)
        assert bad and not told and 'joins' not in out
    out = {}                                # systems with no staff the image shows (both added by an engine): not placed
    told, bad, _ = answer.joined_systems('page 5 systems 1+2 are one system', dict(systems=_cut_systems()), out, {5: []})
    assert bad and not told and 'joins' not in out


def test_a_system_of_one_staff_under_another_is_asked_about():
    import questions
    role = lambda v: dict(role='voice', voices=[v], name=v)
    def asked(systems):
        voices = dict(voices=['S'], tempos=[[5, 0, 0, 96]], flags=[], systems=[dict(page=s['page'], system=s['system'], staves=[role('S') for _ in s['staves']]) for s in systems])
        return [q for q in questions.find(dict(systems=systems), voices, {}, TOPS) if q['kind'] == 'one staff']
    more = [dict(s, page=6 + i, system=0, staves=[*_cut_systems()[0]['staves'], *_cut_systems()[1]['staves']]) for i, s in enumerate(_cut_systems()[:3])]          # other pages, with all six staves
    qs = asked(_cut_systems() + more)
    assert [(q['system'], q['count']) for q in qs] == [(1, (1, 2)), (3, (3, 4))]
    # the question names what the answer to it keeps: the same staves
    assert [q['joins'] for q in qs] == ['p5.st0-5', 'p5.st6-11']
    got = questions.asked_as(qs[0], _cut_systems()[1], {}); assert got['copy'] == [] and 'add up to systems of 6,' in got['here'][1] and got['lines'] == ['page 5 systems A+B are one system'] and 'say all of them in one answer' in got['filling'][1]
    # without them nothing says that six staves belong together
    got = questions.asked_as(asked(_cut_systems())[0], _cut_systems()[1], {}); assert got['copy'] == [] and got['lines'] == ['page 5 systems A+B are one system'] and 'have 5 staves' in got['here'][1] and any('1 for A and 2 for B' in x for x in got['filling'])
    assert [(q['system'], q['count']) for q in asked(_cut_systems(joined=True))] == [(2, (2, 3))]
    solo = [dict(s, staves=s['staves'][:1]) for s in _cut_systems()]         # a piece of one staff throughout: nothing to ask
    assert asked(solo) == []


@pytest.mark.parametrize('sizes,usual,filled', [
    ({1: [6, 6], 2: [5, 1, 5, 1]}, None, set()), ({1: [6, 6, 6], 2: [5, 1, 5, 1]}, 6, {4, 6}),
    ({1: [6, 6, 6, 6], 2: [6, 1, 1, 1, 1, 1, 1]}, 6, {6, 7, 8, 9, 10}),                       # the first one alone belongs to no system above it: that one is full
    ({1: [6, 6, 6, 6], 2: [3, 2, 1, 1, 1, 3]}, 6, {5, 6}), ({1: [6, 6, 6, 6], 2: [4, 1], 3: [1, 6]}, 6, set()),          # not enough of them, and none over the end of a page
    ({1: [5, 5, 5, 5], 2: [2, 2, 1, 1, 4]}, 5, {5, 6, 8}), ({1: [5, 5, 5, 5], 2: [4, 3, 2]}, 5, {6}), ({1: [5, 5], 2: [2, 3]}, None, set()), ({1: [1, 1, 1]}, None, set())])
def test_which_systems_make_up_a_whole_one(sizes, usual, filled):
    import questions
    assert questions.put_together([dict(page=p, staves=[0] * n) for p, ns in sizes.items() for n in ns]) == (usual, filled)


def test_no_join_is_offered_to_be_copied_where_the_rule_is_turned_off(monkeypatch):
    import questions, rules
    monkeypatch.setattr(rules, 'SKIP', {'join-line'}); assert questions.put_together([dict(page=1, staves=[0] * n) for n in (6, 6, 6, 5, 1)]) == (6, set())


def test_the_reading_of_a_straightened_page_counts_only_while_that_page_is_there(tmp_path, monkeypatch):
    import readings
    work = tmp_path
    for v in ('', '-rect'):
        d = work / 'omr' / ('audiveris' + v) / 'p-003'; d.mkdir(parents=True); (d / 'p-003.mxl').write_bytes(b'')
    monkeypatch.setattr(readings, 'AUD_VARIANT', '-rect')
    assert readings.aud_dir(str(work), 3).endswith('audiveris/p-003')          # left from a run that straightened the page
    (work / 'rect').mkdir(); (work / 'rect' / 'p-003.png').write_bytes(b'')
    assert readings.aud_dir(str(work), 3).endswith('audiveris-rect/p-003')


def _page():
    import numpy as np
    return np.zeros((100, 200), np.uint8)


def test_crop_of_cuts_the_place_to_the_page():
    import page_image
    assert page_image.crop_of(_page(), lambda: (10, 50, 20, 80))[0].shape == (40, 60)
    assert page_image.crop_of(_page(), lambda: (-30, 20, -10, 30))[0].shape == (20, 30)


def test_crop_of_without_an_image_of_the_page():
    import page_image
    assert page_image.crop_of(None, lambda: (10, 50, 20, 80)) == (None, 'no image of the page')


def test_crop_of_with_a_value_missing():
    import page_image
    st, s = dict(top=None, bottom=60, spacing=10), dict(extents=[[20, 80]])
    assert page_image.crop_of(_page(), lambda: (st['top'] - 4.5 * st['spacing'], 60, 20, 80)) == (None, 'no place on the page')
    assert page_image.crop_of(_page(), lambda: (10, 50, s['extents'][1][0], 80)) == (None, 'no place on the page')   # fewer extents than bars
    assert page_image.crop_of(_page(), lambda: (10, 50, dict()['x'], 80)) == (None, 'no place on the page')


def test_crop_of_with_a_value_that_is_no_finite_number():
    import page_image
    for v in (float('nan'), float('inf'), -float('inf')):
        assert page_image.crop_of(_page(), lambda: (10, 50, v, 80)) == (None, 'no place on the page')


def test_crop_of_with_bounds_the_wrong_way_round():
    import page_image
    assert page_image.crop_of(_page(), lambda: (10, 50, 80, 20))[0] is None
    assert page_image.crop_of(_page(), lambda: (50, 10, 20, 80))[0] is None


def test_crop_of_outside_the_image():
    import page_image
    assert page_image.crop_of(_page(), lambda: (120, 180, 20, 80))[1] == 'its place lies outside the page image (200x100)'
    assert page_image.crop_of(_page(), lambda: (10, 50, 250, 300))[0] is None


def test_crop_of_smaller_than_two_pixels():
    import page_image
    assert page_image.MIN_SIDE == 2
    assert page_image.crop_of(_page(), lambda: (10, 50, 199, 260))[0] is None       # one column inside the image
    assert page_image.crop_of(_page(), lambda: (99, 150, 20, 80))[0] is None        # one row
    assert page_image.crop_of(_page(), lambda: (98, 150, 198, 260))[0].shape == (2, 2)
