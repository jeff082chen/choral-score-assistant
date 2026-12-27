"""Bars the user leaves out ("leave out bars 6-7"), and the word Ossia on a page (leave_out.py): said in words, refused where the order of the bars needs
them, played in no file whichever time the order comes to them, not written into the score file, and told with the numbers of questions.md."""
import copy, json, os, sys
import xml.etree.ElementTree as ET
from fractions import Fraction as F
import mido, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, export, leave_out as L, notation, playing_order as P, questions, rules, run, was_is  # noqa: E402
from test_playing_order import line, system  # noqa: E402
from test_was_is import VOICES  # noqa: E402


def S(repeats=()):
    """two systems of four bars on page 1, one on page 2; repeats: (first, last), from 1"""
    out = [system(1, 0, 400), system(1, 1, 1000), system(2, 0, 400)]
    for i, s in enumerate(out):
        s.update(lengths=['4'] * 4, repeats=[(2 * any(a == 4 * i + c + 1 for a, _ in repeats), 2 * any(b == 4 * i + c + 1 for _, b in repeats)) for c in range(4)], endings=[[]] * 4)
        for st in s['staves']:
            st['bars'] = [dict(events=[])] * 4
    return out


def said(text, repeats=(), out=None):
    out = {} if out is None else out; told, bad, rest = L.take(text, S(repeats), out)
    return [(x['from'], x['to']) for x in (out.get('order') or {}).get('left_out') or []], told, bad, rest.strip(' .。')


# ---- said
@pytest.mark.parametrize('text, want', [
    ('leave out bars 6-7', [('p1.s1.b1', 'p1.s1.b2')]), ('Leave out bar 3.', [('p1.s0.b2', 'p1.s0.b2')]), ('please leave out the bars 6 to 7', [('p1.s1.b1', 'p1.s1.b2')]),
    ('leave out bars 2-3 and 6-7', [('p1.s0.b1', 'p1.s0.b2'), ('p1.s1.b1', 'p1.s1.b2')]), ('leave out bars 2, 4, and 6-7', [('p1.s0.b1', 'p1.s0.b1'), ('p1.s0.b3', 'p1.s0.b3'), ('p1.s1.b1', 'p1.s1.b2')]),
    ('leave out page 1 system 2 bar 2', [('p1.s1.b1', 'p1.s1.b1')]), ('leave out page 1 system 1 bar 4 - page 1 system 2 bar 1', [('p1.s0.b3', 'p1.s1.b0')]),
    ('略過第 6-7 小節', [('p1.s1.b1', 'p1.s1.b2')]), ('跳過第6到7小節', [('p1.s1.b1', 'p1.s1.b2')]), ('略過第 2-3 小節和第 6-7 小節', [('p1.s0.b1', 'p1.s0.b2'), ('p1.s1.b1', 'p1.s1.b2')]),
    ('略過第 3 小節', [('p1.s0.b2', 'p1.s0.b2')])])
def test_it_is_said_in_words(text, want):
    got, told, bad, rest = said(text); assert (got, len(told), bad) == (want, 1, []) and rest in ('', 'please')


@pytest.mark.parametrize('text', ['leave out 6 of the singers', 'leave out 2 times', 'leave out the piano', 'I will leave the choir', '不要略過休止符'])
def test_other_sentences_are_left_for_the_rest(text):
    got, told, bad, rest = said(text); assert not got and not told and not bad and rest == text


def test_it_is_taken_back_and_said_again_for_some():
    out = {}; said('leave out bars 5-8', out=out)
    assert said('do not leave out bars 6-7', out=out)[0] == [('p1.s1.b0', 'p1.s1.b0'), ('p1.s1.b3', 'p1.s1.b3')]
    assert said('不要略過第 5 小節', out=out)[0] == [('p1.s1.b3', 'p1.s1.b3')] and said("don't leave out bars 1-12", out=out)[0] == []


def test_the_numbers_told_are_those_of_the_list_of_questions():
    """a bar is named by the number questions.md counts it by, not by its place in the playing order"""
    s = S([(1, 4)]); _, told, _, _ = said('leave out page 1 system 2 bar 2 - page 1 system 2 bar 3', [(1, 4)])
    assert told == ['bars 6-7: left out of all files, every time the order comes to them; the other bars keep their numbers'] and P.numbers(s)[1][1:3] == [6, 7]


@pytest.mark.parametrize('text, repeats, why', [
    ('leave out bars 11-13', (), 'no bar 13'), ('leave out page 1 system 3 bar 1', (), 'page 1 has 2 systems'), ('leave out bars 7-6', (), 'bar 6 comes before bar 7'), ('leave out bars 1-12', (), 'nothing would be left'),
    ('leave out bars 3-4', [(3, 8)], 'bars 3-4 cannot be left out: the repeat of bars 3-8 begins there'), ('leave out bars 6-9', [(3, 8)], 'bars 6-9 cannot be left out: the repeat of bars 3-8 ends there'),
    ('leave out bar 8', [(3, 8)], 'bar 8 cannot be left out: the repeat of bars 3-8 ends there'), ('leave out bars 5-6 and 8', [(3, 8)], 'ends there')])
def test_what_cannot_be_is_told_and_nothing_is_done_by_half(text, repeats, why):
    out = {}; got, told, bad, rest = said(text, repeats, out); assert not got and not told and why in bad[0] and rest == '' and not out.get('order')


def test_a_whole_repeat_and_bars_inside_one_can_be_left_out():
    assert said('leave out bars 3-8', [(3, 8)])[0] and said('leave out bars 2-9', [(3, 8)])[0] and said('leave out bars 4-7', [(3, 8)])[0]


@pytest.mark.parametrize('bars, needs', [('8', 8), ('2', 2), ('5-6', 5), ('3-4', None), ('9-10', None)])
def test_a_bar_a_jump_needs_stays(bars, needs):
    out = {}; P.take('after bar 8 go back to bar 2, stop at bar 5', S(), out); got, told, bad, _ = said('leave out bars ' + bars, out=out)
    assert bool(got) == (needs is None) and (needs is None or f'the jump after bar 8 needs bar {needs}' in bad[0])


def test_the_bars_of_a_coda_stay():
    out = {}; P.take('after bar 8 go back to bar 1, after bar 4 go to bar 10', S(), out)
    assert 'needs bar 4' in said('leave out bar 4', out=out)[2][0] and 'needs bar 10' in said('leave out bars 10-11', out=out)[2][0] and said('leave out bar 9', out=out)[0]


def test_what_is_said_later_about_a_repeat_puts_the_bars_back():
    out = {}; said('leave out bars 6-7', out=out); P.take('repeat 6-8 x3', S(), out); got, told, bad, _ = said('', out=out)
    assert got == [] and not bad and told == ['bars 6-7: played again, no longer left out: the repeat of bars 6-8 begins there']
    out = {}; P.take('repeat 3-8 x1', S([(3, 8)]), out); assert said('leave out bar 8', [(3, 8)], out)[0]          # it is played once: there is no repeat


# ---- played
def bars(n, repeats=()):
    return [dict(L=F(4), page=1, system=0, repeat_start=any(a == i for a, _ in repeats), repeat_end=any(b == i for _, b in repeats), ending=None, ending_starts=[], swaps=[], metre=[4, 4]) for i in range(n)]


def events(*notes):
    return [[dict(onset=F(0), dur=F(4), fermata=False, notes=[n])] for n in notes]


def test_the_bars_are_passed_over_every_time_the_order_comes_to_them():
    b = bars(6, [(1, 4)]); L.mark(b, [], dict(left_out=[(2, 3)])); assert P.bar_order(b) == [0, 1, 4, 1, 4, 5]
    b = bars(8, [(1, 4)]); b[4]['times'] = 3; L.mark(b, [], dict(left_out=[(2, 2)])); assert P.bar_order(b).count(2) == 0 and P.bar_order(b).count(3) == 3
    b = bars(6); so = dict(jumps=[dict(after=5, to=0, stop=4, coda_from=None, coda_to=None, repeats=False)], left_out=[(2, 2)]); L.mark(b, [], so)
    assert 2 not in P.bar_order(b, so) and P.bar_order(b, so).count(3) == 2


def test_a_tie_into_the_gap_ends_there_and_does_not_reach_over_it():
    b = bars(4); ev = events((60, True), (60, True), (60, False), (60, False)); L.mark(b, [ev], dict(left_out=[(1, 1)]))
    assert export.sung(b, P.bar_order(b), ev)[0] == [(0, 4, 60), (4, 4, 60), (8, 4, 60)]
    b = bars(4); ev = events((60, True), (60, True), (60, False), (60, False)); L.mark(b, [ev], dict(left_out=[(2, 2)])); assert export.sung(b, P.bar_order(b), ev)[0] == [(0, 8, 60), (8, 4, 60)]


def test_a_tie_that_ends_before_the_gap_is_whole():
    b = bars(3); ev = [[dict(onset=F(0), dur=F(2), fermata=False, notes=[(60, True)]), dict(onset=F(2), dur=F(2), fermata=False, notes=[(60, False)])] for _ in range(3)]
    L.mark(b, [ev], dict(left_out=[(1, 1)])); assert export.sung(b, P.bar_order(b), ev)[0] == [(0, 4, 60), (4, 4, 60)]


def test_the_first_bars_can_go():
    b = bars(3); ev = events((60, False), (62, False), (64, True)); L.mark(b, [ev], dict(left_out=[(0, 1)])); assert P.bar_order(b) == [2] and ev[2][0]['notes'] == [(64, True)]           # before them stands no bar whose ties would end


def test_an_end_of_a_repeat_read_there_since_keeps_the_bars_and_is_told():
    so = dict(left_out=[(3, 4)], jumps=[]); b = bars(6, [(1, 4)]); L.mark(b, [], so)
    assert P.bar_order(b) == [0, 1, 2, 3, 4, 1, 2, 3, 4, 5] and L.not_done(b, so) == ['bars 4-5 are not left out: the repeat of bars 2-5 ends there']
    so = dict(left_out=[(4, 4)], jumps=[]); assert L.not_done(b, so) == ['bar 5 is not left out: the repeat of bars 2-5 ends there'] and L.not_done(bars(6), so) == []


def test_the_score_file_leaves_them_out_and_the_others_keep_their_numbers(tmp_path):
    b = bars(5); b[1]['metre'] = [3, 4]; [x.update(page=2) for x in b[3:]]
    ev = [[dict(onset=F(0), dur=F(4), notes=[(60, i == 0)], spell={60: ('C', 0, 4)}, fermata=False)] for i in range(5)]; L.mark(b, [ev], dict(left_out=[(1, 3)])); f = str(tmp_path / 'x.musicxml')
    notation.write(f, 'x', ['S'], b, {'S': ev}, dict(systems=[]), dict(systems=[]), tempo=80); ms = ET.parse(f).findall('.//measure')
    assert [m.get('number') for m in ms] == ['1', '5'] and len(ms[0].findall('.//divisions')) == 1 and ms[1].find('print') is not None and not list(ET.parse(f).iter('tie')) and len(list(ET.parse(f).iter('metronome'))) == 1
    b = bars(3); L.mark(b, [ev], dict(left_out=[(0, 0)])); notation.write(f, 'x', ['S'], b, {'S': ev}, dict(systems=[]), dict(systems=[]), tempo=80); ms = ET.parse(f).findall('.//measure')
    assert [m.get('number') for m in ms] == ['2', '3'] and ms[0].find('.//divisions') is not None and ms[0].find('.//metronome') is not None


def test_a_bracket_goes_on_over_the_gap(tmp_path):
    b = bars(6, [(0, 4)]); [x.update(ending=1) for x in b[2:5]]; ev = events(*[(60, False)] * 6); [e.update(spell={60: ('C', 0, 4)}) for x in ev for e in x]
    L.mark(b, [ev], dict(left_out=[(3, 3)])); f = str(tmp_path / 'x.musicxml'); notation.write(f, 'x', ['S'], b, {'S': ev}, dict(systems=[]), dict(systems=[]))
    assert [(m.get('number'), e.get('type')) for m in ET.parse(f).findall('.//measure') for e in m.iter('ending') if e.get('number') == '1'] == [('3', 'start'), ('5', 'stop')]
    b = bars(6, [(0, 4)]); [x.update(ending=1) for x in b[2:5]]; L.mark(b, [ev], dict(left_out=[(2, 2)])); notation.write(f, 'x', ['S'], b, {'S': ev}, dict(systems=[]), dict(systems=[]))
    assert [(m.get('number'), e.get('type')) for m in ET.parse(f).findall('.//measure') for e in m.iter('ending') if e.get('number') == '1'] == [('4', 'start'), ('5', 'stop')]


# ---- the steps themselves
def test_every_output_leaves_out_the_same_bars(tmp_path, monkeypatch):
    """three bars played twice, the middle one left out: the voice, its lines, the piano, all.mid, the score file. The last notes before it are tied into it"""
    work = tmp_path / 'work'; work.mkdir(); pitches = [('G', 'C'), ('A', 'D'), ('G', 'C'), ('G', 'C')]
    bar = lambda c: dict(events=[dict(onset=str(q), dur='1', rest=False, pitches=[[pitches[c][0], 0, 4], [pitches[c][1], 0, 5]], ties=[c == 0 and q == 3] * 2) for q in range(4)])
    fused = dict(pages=[1], systems=[dict(page=1, system=0, ncol=4, lengths=['4'] * 4, repeats=[[0, 0]] * 4, metre_a=[[4, 4]] * 4, conflicts=[], staves=[dict(staff=k, key=0, bars=[bar(c) for c in range(4)]) for k in (0, 1)])])
    order = dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b2', 'times': 2}], left_out=[{'from': 'p1.s0.b1', 'to': 'p1.s0.b1'}])
    json.dump(fused, open(work / 'fused.json', 'w')); json.dump(dict(order=order), open(tmp_path / 'answers.json', 'w')); json.dump(dict(pdf='x.pdf', work='work', source=dict(kind='pdf')), open(tmp_path / 'job.json', 'w'))
    json.dump(dict(voices=['S'], systems=[dict(page=1, system=0, evidence=dict(tempo=[dict(col=0, kind='mark', bpm=60, text='60')]), staves=[dict(role='voice', voices=['S'], name='S'), dict(role='keyboard', voices=[], name='piano')])]), open(work / 'voices.json', 'w'))
    monkeypatch.setattr('sys.argv', ['export.py', str(tmp_path / 'job.json'), '--no-audio']); export.main(); out = tmp_path / 'out'; files = sorted(f.name for f in (out / 'midi').iterdir())
    assert len(files) >= 4 and 'all.mid' in files and any('piano' in x for x in files)
    for name in files:
        for t in mido.MidiFile(out / 'midi' / name).tracks[1:]:
            now, on, first = 0, {}, set()
            for m in t:
                now += m.time
                if m.type == 'note_on' and m.velocity:
                    on.setdefault(now // 1920, set()).add(m.note % 12); first.add(now)
            assert sorted(on) == [0, 1, 2, 3, 4] and first >= {1920 * k for k in range(5)} and not {9, 2} & set.union(*on.values()), name          # bars 1, 3, 1, 3, 4: no A, no D
    exp = json.load(open(out / 'export_report.json')); assert exp['bars_played'] == 5 and exp['playing_order']['left_out'] == [dict(first=2, last=2)] and exp['playing_order']['bars'] == '1, 3, 1, 3-4' and not exp['playing_order']['not_applied']
    assert [m.get('number') for m in ET.parse(out / 'score.musicxml').findall('.//measure')] == ['1', '3', '4'] and not list(ET.parse(out / 'score.musicxml').iter('tie'))


def test_the_report_names_the_bars(tmp_path, monkeypatch):
    from test_rest_signs import run_all
    who = dict(systems={'p1.s0': dict(staves=['S'])}); at = lambda c: [{'from': f'p1.s0.b{c}', 'to': f'p1.s0.b{c}'}]
    _, exp, report = run_all(tmp_path / 'a', monkeypatch, answers=who); assert 'left out as you said' not in report and 'left_out' not in (exp.get('playing_order') or {})
    _, exp, report = run_all(tmp_path / 'b', monkeypatch, answers=dict(who, order=dict(left_out=at(0), times=[{'from': 'p1.s0.b1', 'to': 'p1.s0.b1', 'times': 1}])))
    assert '- bar 1: left out as you said, of every MIDI and sound file and of the score file (score.musicxml); the other bars keep their numbers' in report and exp['bars_played'] == 1
    _, exp, report = run_all(tmp_path / 'c', monkeypatch, answers=dict(who, order=dict(left_out=at(1), times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': 2}])))
    assert '- NOT APPLIED: bar 2 is not left out: the repeat of bars 1-2 ends there' in report and exp['bars_played'] == 4 and 'left_out' not in exp['playing_order']


# ---- answered
def test_the_sentence_alone_is_an_answer_and_what_changes_is_shown(tmp_path, monkeypatch, capsys):
    from test_names_asked import piece
    piece(tmp_path); monkeypatch.setattr(answer.guide, 'ask', lambda *_: pytest.fail('the model is not to be asked')); go = lambda text: (monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), text]), answer.main(), capsys.readouterr().out)[2]
    said_ = go('leave out bars 3-4'); kept = json.load(open(tmp_path / 'answers.json'))
    assert kept['order']['left_out'] == [{'from': 'p2.s0.b0', 'to': 'p2.s0.b1'}] and 'bars 3-4: left out of all files' in said_ and 'bars 3-4: played -> left out' in said_
    said_ = go('do not leave out bar 4'); assert 'bar 4: left out -> played' in said_ and json.load(open(tmp_path / 'answers.json'))['order']['left_out'] == [{'from': 'p2.s0.b0', 'to': 'p2.s0.b0'}]


def test_what_changes_is_shown_for_bars_that_are_new_or_taken_back():
    s = S(); at = lambda a, b: dict(order=dict(left_out=[{'from': P.slots(s)[a - 1], 'to': P.slots(s)[b - 1]}])); v = copy.deepcopy(VOICES)
    assert was_is.lines({}, at(6, 7), s, v) == ['bars 6-7: played -> left out'] and was_is.lines(at(6, 7), {}, s, v) == ['bars 6-7: left out -> played'] and was_is.lines(at(6, 7), at(6, 6), s, v) == ['bar 7: left out -> played']


def test_the_model_may_put_it_into_the_form_and_the_form_is_checked():
    def forms(text, form):
        out = {}; answer.in_forms([text], text, [], S(), dict(systems=[dict(staves=[]) for _ in S()]), out, lambda *_: dict(forms=[dict(part=1, form=form)])); return (out.get('order') or {}).get('left_out')
    assert forms('we never sing 6 to 7', 'leave out bars 6-7') == [{'from': 'p1.s1.b1', 'to': 'p1.s1.b2'}] and not forms('we never sing 6 to 7', 'leave out bars 6-8') and 'leave out bars A-B' in answer.FORMS


def test_what_answers_json_may_hold():
    ok = dict(order=dict(left_out=[{'from': 'p1.s1.b2', 'to': 'p1.s1.b3'}])); assert answer_form.split(ok)[0] == ok and not answer_form.split(ok)[1] and answer_form.split(dict(order=dict(left_out=[{'from': 6, 'to': 7}])))[1]


# ---- the word on the page
def ossia(y, page=1, text='Ossia*'):
    return L.printed({page: line(text, 320, y, 20)}, S())


@pytest.mark.parametrize('y, yes', [(370, True), (300, True), (299, False), (500, True), (690, False), (800, False), (900, True), (660, True)])
def test_the_word_counts_in_a_system_and_right_over_it(y, yes):
    """a staff is 80 high here, the systems reach from 400 to 680 and from 1000 to 1280; one that stands apart has a staff of its own"""
    assert bool(ossia(y)) == yes


def test_only_the_word_itself_and_over_bars():
    assert not ossia(370, text='Kossiak') and ossia(370, text='OSSIA:') and not ossia(370, page=5) and not L.printed({1: line('Ossia', 950, 370)}, S()) and [d['col'] for d in ossia(370)] == [1]


def test_the_rule_can_be_left_out(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'ossia-read'}); assert ossia(370) == []


def test_one_notice_for_a_piece_that_gives_no_bars_to_copy():
    ds = ossia(370) + ossia(370, page=2); q, = L.asked(ds, S(), None)
    assert rules.informs(q) and 'page 1: "Ossia*" near bar 2, page 2: "Ossia*" near bar 10' in q['note'] and 'go by the picture and the page' in q['note'] and 'do not leave out bars:' in questions.IN_LETTERS['ossia-read'] and 'leave out' not in q['note'] and '"leave out bars A-B"' in questions.IN_LETTERS['ossia-read'] and q['picture'] == dict(page=1, box=ds[0]['box'])
    assert not L.take(questions.IN_LETTERS['ossia-read'], S(), {})[0]


def test_a_page_the_user_has_left_bars_out_of_is_not_told_again():
    ds = ossia(370) + ossia(370, page=2); order = lambda *p: dict(left_out=[{'from': f'p{x}.s0.b1', 'to': f'p{x}.s0.b1'} for x in p])
    q, = L.asked(ds, S(), order(1)); assert q['page'] == 2 and 'page 1' not in q['note'] and L.asked(ds, S(), order(1, 2)) == []


def test_the_word_comes_from_the_page_to_the_list_and_to_the_report(tmp_path, monkeypatch):
    from test_rest_signs import SP, TOP, run_all
    md, _, report = run_all(tmp_path, monkeypatch, words=[('Ossia', 90, 520, TOP - 2 * SP, 580, TOP - SP)], answers=dict(systems={'p1.s0': dict(staves=['S'])}))
    assert all('The word for another version of some bars was read' in ' '.join(x.split()) for x in (md, report))


def _made(path, monkeypatch, gone):
    """six bars, two to a system: 4/4 at 60 without flats; bars 3 and 4 bring 3/4, three flats, the mark 120 and a rit. at bar 4; nothing new is printed at 5 and 6. Every voice, and a piano"""
    work = path / 'work'; work.mkdir(parents=True); L = [4, 4, 3, 3, 3, 3]
    bar = lambda c: dict(events=[dict(onset=str(q), dur='1', rest=False, pitches=[['CDEFGA'[c], 0, 4]], ties=[False]) for q in range(L[c])])
    systems = [dict(page=1, system=s, ncol=2, lengths=[str(L[2 * s])] * 2, repeats=[[0, 0]] * 2, metre_a=[[L[2 * s], 4]] * 2, conflicts=[],
                    staves=[dict(staff=k, key=-3 if s else 0, bars=[bar(2 * s), bar(2 * s + 1)]) for k in (0, 1)]) for s in range(3)]
    tempo = {0: [dict(col=0, kind='mark', bpm=60, text='60')], 1: [dict(col=0, kind='mark', bpm=120, text='120'), dict(col=1, kind='slower', text='rit.')]}
    who = [dict(page=1, system=s, evidence=dict(tempo=tempo.get(s, [])), staves=[dict(role='voice', voices=['S'], name='S'), dict(role='keyboard', voices=[], name='piano')]) for s in range(3)]
    json.dump(dict(pages=[1], systems=systems), open(work / 'fused.json', 'w')); json.dump(dict(voices=['S'], systems=who), open(work / 'voices.json', 'w'))
    json.dump(dict(order=dict(left_out=[{'from': f'p1.s{a // 2}.b{a % 2}', 'to': f'p1.s{b // 2}.b{b % 2}'} for a, b in gone])), open(path / 'answers.json', 'w'))
    json.dump(dict(pdf='x.pdf', work='work', source=dict(kind='pdf')), open(path / 'job.json', 'w'))
    monkeypatch.setattr('sys.argv', ['export.py', str(path / 'job.json'), '--no-audio']); export.main()
    files = {}
    for f in sorted((path / 'out' / 'midi').iterdir()):
        head, *tracks = mido.MidiFile(f).tracks; state, change, now = {}, {}, 0
        for m in head:
            now += m.time
            if m.type in ('set_tempo', 'time_signature', 'key_signature'):
                state[m.type] = {k: v for k, v in m.dict().items() if k != 'time'}; change[now] = dict(state)
        at = lambda t: change[max(k for k in change if k <= t)]; notes = []
        for i, tr in enumerate(tracks):
            now = 0
            for m in tr:
                now += m.time
                if m.type == 'note_on' and m.velocity:
                    notes.append((now, i, m.note, m.velocity, at(now)))
        files[f.name] = sorted(notes, key=lambda x: x[:3])
    return files


@pytest.mark.parametrize('gone', [[(2, 3)], [(2, 2)], [(3, 3)], [(3, 4)], [(0, 1)], [(1, 1), (4, 4)]])
def test_what_is_still_played_keeps_its_loudness_tempo_metre_and_key(tmp_path, monkeypatch, gone):
    whole, cut = _made(tmp_path / 'a', monkeypatch, []), _made(tmp_path / 'b', monkeypatch, gone); starts = [480 * x for x in (0, 4, 8, 11, 14, 17, 20)]
    out = [(starts[a], starts[b + 1]) for a, b in gone]; assert whole.keys() == cut.keys() and len(cut) >= 4
    for f, notes in whole.items():
        assert cut[f] == [(t - sum(b - a for a, b in out if t >= b), *x) for t, *x in notes if not any(a <= t < b for a, b in out)], f


def test_a_change_printed_in_the_bars_left_out_holds_after_them(tmp_path, monkeypatch):
    for f, notes in _made(tmp_path, monkeypatch, [(2, 3)]).items():
        before, after = [next(x[4] for x in notes if x[0] == t) for t in (0, 480 * 8)]
        assert (mido.tempo2bpm(before['set_tempo']['tempo']), before['time_signature']['numerator'], before['key_signature']['key']) == (60, 4, 'C')
        assert 60 < round(mido.tempo2bpm(after['set_tempo']['tempo'])) < 120 and (after['time_signature']['numerator'], after['key_signature']['key']) == (3, 'Eb'), f      # the rit. of bar 4 goes on
        slowing = [next(x[4]['set_tempo']['tempo'] for x in notes if x[0] == 480 * t) for t in (8, 9, 10)]; assert slowing == sorted(set(slowing)), f


def test_lengths_repeats_and_a_bar_left_out_in_one_answer_hold_together(tmp_path):
    """a bar of three inside a repeat, one left out beside it, one of eight after it: each is taken, and the notes begin where they should"""
    import breves
    s = [dict(page=1, system=0, ncol=5, lengths=['4'] * 5, staves=[])]; out = {}; said = 'bar 2 is 3 beats long\nbar 5 is 8 beats long\nleave out bar 3\nrepeat 1-4 x2'
    a, bad, said = breves.take(said, s, out); c, bad2, said = P.take(said, s, out); d, bad3, said = L.take(said, s, out); assert len(a) == 2 and len(c) == 1 == len(d) and not bad + bad2 + bad3 and not said.strip()
    b = bars(5, [(0, 3)])
    for i, n in breves.said_of(out, 1, 0).items():
        b[i]['L'] = n
    so = P.said_order(out['order'], s)[0]; P.repeats_set(b, so); ev = events(*[(60 + i, False) for i in range(5)]); ev[1][0]['dur'] = F(3); ev[4][0]['dur'] = F(8); L.mark(b, [ev], so)
    assert [x[0] for x in export.sung(b, P.bar_order(b, so), ev)[0]] == [0, 4, 7, 11, 15, 18, 22] and [x[2] for x in export.sung(b, P.bar_order(b, so), ev)[0]] == [60, 61, 63, 60, 61, 63, 64]
