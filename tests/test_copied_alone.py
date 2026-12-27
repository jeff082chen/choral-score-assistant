"""Every line a question shows to be copied is applied when it is handed in alone. One that needs another line beside it is no line to copy: it is explained."""
import json, os, re, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, breves, names_over, places, playing_order, questions, staff_hints  # noqa: E402
import test_names_over as T  # noqa: E402

LAYOUT = 'v:S v:A'


def score():
    """page 1 with two systems and page 2 with one, S and A, two bars each"""
    ss, v = T.score([['S', 'A']] * 3); ss[1].update(page=1, system=1); ss[2].update(page=2); v.update(voices=['S', 'A'], tempos=[[1, 0, 0, 96]], flags=[])
    for st in ss[1]['staves']:
        st.update(top=st['top'] + 400, bottom=st['bottom'] + 400)
    for s, x in zip(ss, v['systems']):
        x.update(page=s['page'], system=s['system'], layout_read=LAYOUT)
        for r in x['staves']:
            r['name'] = r['voices'][0]
    return ss, v


def names(at):
    def make(ss, v, monkeypatch):
        monkeypatch.setattr(staff_hints, 'names_of', lambda q: at); monkeypatch.setattr(staff_hints, 'lines', lambda q, i: [])
        kind = next(iter(questions.TAKEN)); return questions.asked_as(dict(kind='names', asked_for=kind, note='n', layout=LAYOUT, systems=3, at=[[1, 1], [1, 2], [2, 1]], rows=[dict(clef=None, label='', taken='S')] * 2), ss[0], {LAYOUT: 'L1'})
    return make


def given(ss, v, _):
    q, = [q for q in questions.find(dict(systems=ss), v, dict(systems={'p1.s0': dict(staves=['T', 'B'], every=LAYOUT)})) if 'Does your answer hold' in q.get('parts', {}).get('ask', '')]; return q['parts']


def end_of_repeat(ss, v, _):
    ss[1]['ends_unseen'] = [0]; ss[1]['repeats'] = [(0, 4), (0, 0)]; q, = questions.ends_asked(ss, None); return q['parts']


def eights(ss, v, _):
    ss[0]['staves'][1]['eight_asked'] = ss[2]['staves'][1]['eight_asked'] = 'image'; q, = questions.eights(ss, v); return q['parts']


def over(*printed, silent=()):
    def make(ss, v, _):
        for i, k in silent:
            for b in ss[i]['staves'][k]['bars']:
                b['events'] = b['a'] = [dict(onset='0', dur='4', pitches=[], ties=[], rest=True, fermata=False, pos=[0, 0], whole_rest=True)]
        W = [w for i, k, x, text in printed for w in T.words(text, x, 178 + 150 * k)]; q = names_over.asked(names_over.open_(names_over.printed({2: W}, ss), ss, v), ss, v)[0]; return q['parts']
    return make


def words(*ds, repeats=()):
    return lambda ss, v, _: playing_order.asked([dict(dict(page=1, text=d['kind']), **d) for d in ds], ss, list(repeats), None)[0]['parts']


def all_verses(ss, v, _):
    q, = playing_order.verses_repeated_asked([dict(page=1, system=0, text='1. 2. 3.', first=0, last=1, times=3)], ss); return q['parts']


def double_whole_notes(ss, v, _):
    for k, durs in enumerate((('4', '2', '2'), ('4',))):
        ev = [dict(onset=str(i * 4 if i < 2 else 6), dur=d, pitches=[60], ties=[], rest=False, fermata=False) for i, d in enumerate(durs)]; ss[0]['staves'][k]['bars'][0].update(events=ev, h=ev, a=None)
    ss[0]['lengths'][0] = '4'; q, = breves.asked(ss); return q['parts']


def some_times(ss, v, _):
    d = dict(kind='only', page=1, text='2nd time only', system=0, staff=0, col=1, times=2, alone=True); ss[0]['repeats'] = [(0, 0), (0, 4)]; q, = playing_order.only_asked(playing_order.only_open([d], ss, v, [(0, 1)], None), ss); return q['parts']


asked_as = lambda q: lambda ss, v, _: questions.asked_as(dict(q, note='n', page=1), ss[0], {})
CASES = {
    'double whole notes': (double_whole_notes, 1),
    'all the verses of a repeat': (all_verses, 1), 'only some of the times': (some_times, 1),
    'names, every system': (names(('', {0: 'T', 1: 'A'})), 1), 'names, one system': (names((' p1 s2', {0: 'T', 1: 'piano'})), 1), 'the answer given before': (given, 2),
    'the end of a repeat': (end_of_repeat, 0), 'an 8 under the clef': (eights, 2), 'one staff': (asked_as(dict(kind='one staff', count=(1, 2), usual=4, fills=True)), 0),
    'no words': (asked_as(dict(kind='no words', voice='A', bars=[(1, 2)], number=1, staff=1)), 0), 'who sings': (over((2, 1, 10, 'Tenor'), (2, 1, 700, 'Alto')), 0),
    'how often': (words(dict(kind='times', times=3), repeats=[(0, 2)]), 1), 'a jump': (words(dict(kind='jump', to='start', then='fine', system=2, col=1), dict(kind='fine', system=1, col=0)), 1)}


def alone(tmp_path, monkeypatch, capsys, line, made=None):
    """the line handed in as the whole answer, the model not there -> (what is kept, what is said)"""
    ss, v = made or score(); (tmp_path / 'work').mkdir(exist_ok=True); p = tmp_path / 'answers.json'; p.unlink(missing_ok=True)
    shapes = places.numbered({places.slot(s): places.shape(s, x['layout_read']) for s, x in zip(ss, v['systems'])}, ss)
    for name, d in (('job.json', dict(pdf='x.pdf', source=dict(kind='pdf'), work='work')), ('work/fused.json', dict(pages=[1, 2], systems=ss)), ('work/voices.json', v), ('work/questions.json', []), ('work/' + places.FILE, shapes),
                    ('work/staves.json', {str(k): [dict(lines=[st['top']]) for s in ss if s['page'] == k for st in s['staves']] for k in (1, 2)})):
        (tmp_path / name).write_text(json.dumps(d))
    monkeypatch.setattr(answer, 'done_now', lambda *a: []); monkeypatch.setattr(answer.guide, 'ask', lambda *a, **k: pytest.fail(f'the model is asked about "{line}"')); monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), line]); capsys.readouterr(); answer.main()
    return json.loads(p.read_text()), capsys.readouterr().out


SAID = {'the end of a repeat': ('for A and', 'and it is not played'), 'one staff': ('this program takes it to belong there', 'with 1 for A and 2 for B', 'say all of them in one answer, one line for each', 'with a staff still missing is named wrong'),
        'no words': ('It is staff 2 of page 1 system 1. The files take it to be sung', 'with 2 for K'), 'who sings': ('The words may hold up to bar', 'M: the last bar that is meant')}


@pytest.mark.parametrize('case', SAID)
def test_one_that_gives_no_line_says_what_was_read_and_what_to_put_in(monkeypatch, case):
    assert CASES[case][1] == 0; p = CASES[case][0](*score(), monkeypatch); told = ' '.join([*p['here'], *p['filling']])
    for x in SAID[case]:
        assert x in told, x


KEPT = ('systems', 'order', 'joins', 'octaves', 'notes', 'rests', 'swaps', 'settings', 'lengths')


@pytest.mark.parametrize('case', CASES)
def test_it_is_applied(tmp_path, monkeypatch, capsys, case):
    make, n = CASES[case]; ss, v = score(); lines = make(ss, v, monkeypatch)['copy']; assert len(lines) == n
    if not n:
        p = make(*score(), monkeypatch); assert any(questions.stand_in(x) for x in p['lines']) or p['lines'] == ['?']
    for line in lines:
        kept, said = alone(tmp_path, monkeypatch, capsys, line, (ss, v))
        assert answer_form.split(kept)[1] == [], line            # every later step reads it through this
        assert any(kept.get(k) for k in KEPT) and not kept['unclear'] and 'NOT ' not in said and 'nothing' not in said.split('What this answer changes')[1].split('\n')[1], (line, said)


def test_a_line_that_is_refused_alone_is_explained_with_the_other_one(tmp_path, monkeypatch, capsys):
    ss, v = score(); p = over((2, 1, 10, 'Soprano'), (2, 1, 700, 'Alto'))(ss, v, monkeypatch); assert p['copy'] == [] and p['lines'] == ['?']
    one, two = re.findall(r'"(page .*?)"', ' '.join(p['filling'])); kept, said = alone(tmp_path, monkeypatch, capsys, one); assert 'NOT ' in said and not any(kept.get(k) for k in KEPT)
    assert 'NAME' in two; kept, said = alone(tmp_path, monkeypatch, capsys, one + '\n' + two.replace('NAME', 'A')); assert 'NOT ' not in said and len(kept['systems']['p2.s0']['changes']) == 2
    ss, v = score(); assert over((2, 1, 10, 'Soprano'), (2, 1, 700, 'Alto'), silent=[(2, 0)])(ss, v, monkeypatch)['lines'] == [re.sub(r'bar (\d+) is', r'bars \1-M are', one)]            # nothing on the other staff: one line is enough


def test_every_place_that_offers_lines_to_copy_has_a_case_here():
    """a new kind of question with a line to copy belongs into CASES (questions.py has one more, whole=True of the notice about pages cut wrong, which offers no line). A kind with 0 lines there was measured to be wrong too often when copied: it names what was read, and its line has letters"""
    src = {f: open(os.path.join(HERE, '..', 'pipeline', f)).read() for f in os.listdir(os.path.join(HERE, '..', 'pipeline')) if f.endswith('.py') and f != 'export.py'}
    assert {f: n for f, s in src.items() if (n := len(re.findall(r'\], whole=|copy=copy\)', s)))} == {'questions.py': 4, 'playing_order.py': 4, 'breves.py': 1}
