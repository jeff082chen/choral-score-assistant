"""Every rule that puts something to the user is taken through the whole of questions.py, to questions.md and its pictures: each alone, and all of
them in one piece. A rule that is registered as one that asks and has no such case here fails this test, and so does a kind of question without one.
(A question and a notice once used one name for two things, and a score that had the question got no list at all: no test had taken that question to the page.)"""
import ast, glob, json, os, re, sys
import cv2, numpy as np, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); PIPE = os.path.join(HERE, '..', 'pipeline'); sys.path[:0] = [PIPE, HERE]
import answer, free_repeats, leave_out, names_over, playing_order as P, questions, rules  # noqa: E402
from test_playing_order import line  # noqa: E402

TOPS = (400, 1000, 1160)


def note(onset, dur, x, pitch=('G', 0, 4)):
    return dict(onset=str(onset), dur=str(dur), pitches=[list(pitch)], ties=[], rest=False, fermata=False, pos=[x, 0], whole_rest=False)


def bar(x, *durs):
    ev, t = [], 0
    for d in durs:
        ev.append(note(t, d, x + 10 + 20 * t)); t += d
    return dict(L='4', events=ev, h=ev, a=[], status='agree', source='homr')


class Piece:
    """a page of two systems for every case, two sung staves of four bars in each; a case changes its own page only"""
    def __init__(self, n):
        self.systems, self.voices, self.flags, self.said, self.directions = [], [], [], [], []
        self.more, self.fused, self.files, self.tempos = {}, {}, {}, [[1, 0, 0, 96]]
        for p in range(1, n + 1):
            for k in (0, 1):
                self.systems.append(dict(page=p, system=k, ncol=4, lengths=['4'] * 4, extents=[(100 + 200 * c, 300 + 200 * c) for c in range(4)], repeats=[(0, 0)] * 4, endings=[[]] * 4, conflicts=[]))
                self.voices.append(dict(page=p, system=k)); self.row(p, k, 'S A')

    def at(self, page, k=0):
        return next(i for i, s in enumerate(self.systems) if s['page'] == page) + k

    def row(self, page, k, names, beside=(), above='', **ev):
        """the staves of a system: their names, what is printed beside them and over the system; ev: more of what was seen at staves (staff: dict)"""
        i = self.at(page, k); names = names.split(); s, v = self.systems[i], self.voices[i]
        s['staves'] = [dict(staff=j, top=TOPS[k] + 120 * j, bottom=TOPS[k] + 40 + 120 * j, spacing=10, x0=100, clef=['G', 2, 0], bars=[bar(100 + 200 * c, 1, 1, 1, 1) for c in range(4)]) for j in range(len(names))]
        v['staves'] = [questions.role_of(n) for n in names]; v['layout_read'] = questions.layout_key(v['staves'])
        v['evidence'] = dict(text_above=above, tempo=[], staves=[dict(dict(label=beside[j] if j < len(beside) else '', clef=['G', 2, 0], lyrics=3), **ev.get(f's{j}', {})) for j in range(len(names))])

    def asks_names(self, page, note='3 voice staves of 4 without printed names: assumed', **more):
        self.flags.append(dict(system=self.at(page), page=page, note=note, **(more or dict(uncertain=True))))

    def words(self, page, *lines):
        """words printed on the page, read as voices.py reads them; the same words are given once"""
        for d in self.printed({page: [w for l in lines for w in l]}):
            if d not in self.directions:
                self.directions.append(d)

    def printed(self, w):
        out = P.printed(w, self.systems) + names_over.printed(w, self.systems) + free_repeats.printed(w, self.systems) + leave_out.printed(w, self.systems); have = {d['kind'] for d in out}
        return out + [d for d in P.verses(w, self.systems) if 'verses' not in have]

    def ask(self, tmp_path, monkeypatch):
        """questions.py from its command line -> (questions.md in one line, questions.json)"""
        work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True)
        for p in {s['page'] for s in self.systems}:
            cv2.imwrite(str(work / 'pages' / f'p-{p:03d}.png'), np.full((1500, 1000, 3), 255, np.uint8))
        voices = dict(voices=['S', 'A'], tempos=self.tempos, flags=self.flags, systems=self.voices, directions=self.directions, **self.more)
        for name, d in {'fused.json': dict(self.fused, systems=self.systems), 'voices.json': voices, **self.files}.items():
            (work / name).write_text(json.dumps(d))
        (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work')))
        monkeypatch.setattr(sys, 'argv', ['questions.py', str(tmp_path / 'job.json'), '--out', str(tmp_path / 'out')])
        with pytest.raises(SystemExit) as end:
            questions.main()
        md = (tmp_path / 'out' / 'questions.md').read_text(); qs = json.load(open(work / 'questions.json')); shown = re.findall(r'!\[\]\((.*?)\)', md)
        assert end.value.code == (3 if [q for q in qs if not rules.informs(q)] else 0) and len(shown) == len(set(shown)) >= len(qs)
        assert all(cv2.imread(str(tmp_path / 'out' / x)) is not None for x in shown) and {q['image'] for q in qs} <= set(shown)
        return ' '.join(md.split()), qs


def jump(p, n):
    p.words(n, line('D.S. al Fine', 700, 940, 10))


def sign(p, n):
    jump(p, n); p.directions += P.signs({n: [(310, 360, 330, 390)]}, p.systems)


def fine(p, n):
    jump(p, n); p.directions += [dict(d, again=True) for d in P.fines({n: line('Fine', 720, 370, 10)}, p.systems)]


def only(p, n):
    repeat(p, n, a=0, b=3); p.words(n, line('2nd time only', 320, 370, 10))


def only_end(p, n):
    p.row(n, 0, 'S5 A'); repeat(p, n); p.words(n, line('2nd time only', 520, 370, 10))       # another voice: the words over the same one again would be the end of the first


def repeat(p, n, k=0, a=1, b=2):
    s = p.systems[p.at(n, k)]; s['repeats'] = [(2 * (c == a), 2 * (c == b)) for c in range(4)]; return s


def verses(p, n, *numbers):
    p.words(n, [(f'{v}.', 90, 320, 450 + 15 * i, 330, 460 + 15 * i) for i, v in enumerate(numbers)])


def verses_again(p, n):
    repeat(p, n); verses(p, n, 1, 2, 3)


def unseen(p, n):
    repeat(p, n)['ends_unseen'] = [2]


def ending(p, n):
    s = p.systems[p.at(n, 1)]; s['repeats'] = [(0, 0)] * 2 + [(0, 2), (0, 0)]; s['endings'] = [['1'], [], ['1'], []]; p.systems[p.at(n)]['repeats'] = [(0, 0), (2, 0), (0, 0), (0, 0)]


def breve(p, n, alone=False):
    s = p.systems[p.at(n)]; st = s['staves']
    for x, durs in zip(st, ((4,), (4,)) if alone else ((4, 2, 2), (4,))):
        x['bars'][1] = bar(300, *durs)
    if alone:
        s['metre_a'] = [[4, 2], None, None, None]


def before(p, n):
    p.row(n, 0, 'Solo A'); p.row(n, 1, 'S A1'); p.flags.append(dict(system=p.at(n, 1), page=n, note='3 voice staves of 4 without printed names: assumed', uncertain=True))


def aside(p, n):
    p.fused.setdefault('set_aside', []).append(dict(page=n, system=2, ncol=1, staves=[dict(top=1250, bottom=1290, spacing=10, holds=['4 notes', 'nothing'])]))


def one_staff(p, n):
    p.row(n, 1, 'S')


def one_staff_twice(p, n):
    """two systems of one staff under a system of two"""
    i = p.at(n, 1); p.systems.insert(i + 1, dict(p.systems[i], system=2)); p.voices.insert(i + 1, dict(p.voices[i], system=2)); p.row(n, 1, 'S'); p.row(n, 2, 'A')


def no_words(p, n):
    p.row(n, 0, 'S Mez', s1=dict(lyrics=0))


def drum(p, n):
    p.files['percussion.json'] = dict(first_bar_number=1, unsolved=[dict(staff='Drum', bar=2, system=p.at(n), page=n, note='its marks do not fill the bar')],
                                      instruments=[dict(name='Drum', printed=[1], bars=[1], continued=[dict(system=p.at(n), page=n, from_bar=0, printed_number=4, beat=None, text='sim.')])])


def no_tempo(p, n):
    p.tempos.clear()


def names(row, beside=(), above='', others=(), note=None, **ev):
    """a layout whose names are asked for; others: the rows of the second system"""
    def put(p, n):
        p.row(n, 0, row, beside, above, **ev); p.asks_names(n, **({} if note is None else dict(note=note(), told=True)))
        if others:
            p.row(n, 1, *others[:1], **(others[1] if len(others) > 1 else {}))
    return put


def groups():
    from test_two_groups import F, G, TWO, notes, row
    return notes(row(TWO), [G, G, G, G, F], [G, G, G, F])[1][0][1]


def cut(p, n):
    p.more['cut_pages'] = [dict(page=n, pairs=[[1, 2]])]


def eight(p, n):
    p.systems[p.at(n)]['staves'][0]['eight_asked'] = 'both'


def lone(p, n):
    p.systems[p.at(n)]['fermatas_left'] = [dict(col=1, staff=0, onset='2')]


def rests(p, n):
    p.voices[p.at(n)]['evidence']['rest_signs'] = [dict(col=1, side='before', signs=1, staves=2)]


# the rules that put something to the user: how a page comes to it, and words that only it brings into questions.md
CASES = {
    'octave-clef-ask': (eight, 'An 8 may be printed under the treble clef of S'),
    'repeat-end-unseen': (unseen, 'by one of the two reading programs only'),
    'breve-asked': (breve, '8 beats long'),
    'fermata-alone-told': (lone, 'A fermata was read by one of the two reading programs only'),
    'breve-alone': (lambda p, n: breve(p, n, True), 'look at bar'),
    'ending-start-asked': (ending, 'numbered 1 was also read earlier in this repeat'),
    'rest-asked': (rests, 'A sign for several bars of rest'),
    'direction-order': (jump, '"D.S. al Fine"'),
    'count-left-open': (lambda p, n: p.words(n, line('can be repeated as many times as desired', 100, 1400)), 'Words that leave open how often something is repeated were read'),
    'repeat-on-its-own': (lambda p, n: p.words(n, line('enter and repeat individually', 100, 1400)), 'Words that tell each singer or group to repeat for itself were read'),
    'ossia-read': (lambda p, n: p.words(n, line('Ossia', 320, 370, 10)), 'The word for another version of some bars was read'),
    'sign-read': (sign, 'The sign (\U0001d10b) was read over bar'),
    'fine-again': (fine, 'Fine: page'),
    'direction-only': (only, '"2nd time only"'),
    'only-end': (only_end, 'is the last bar of the repeat: that is taken as the end'),
    'verses-numbered': (lambda p, n: verses(p, n, 1, 2), 'no repeat sign was read there'),
    'verses-repeated': (verses_again, 'Numbered verses stand under the notes of a repeat, more than two'),
    'direction-who': (lambda p, n: p.words(n, line('Tenor', 320, 370, 10)), '"Tenor" is printed over staff 1'),
    'two-groups': (names('S1 S2 A T', note=groups), 'two groups of singers'),
    'solo-printed-over': (names('S1 A1', above='Soli'), 'Read above the top staff'),
    'solo-before': (before, 'In the last system before with as many voice staves'),
    'descant-letter': (names('S2 A2', beside=('D',)), 'a "D" alone is read'),
    'brace-with-words': (names('S A1', s0=dict(braced=True)), 'a brace joins staves 1 and 2'),
    'percussion-elsewhere': (names('S1 A2 T', others=('S A T', dict(s2=dict(clef=['percussion'])))), 'has a percussion clef'),
    'staff-more-elsewhere': (names('S+A+Descant B', others=('Descant S+A B',)), 'Other systems have one voice staff more'),
    'join-line': (one_staff_twice, 'this program takes it to belong there'),
    'system-cut-doubt': (cut, 'may be cut wrong'),
}
# the kinds of question no rule of the list above brings: the same, by kind
KINDS = {
    'layout': (names('S1 A3'), 'What is each staff, top to bottom?'),
    'names': (names('S3 A3', note=lambda: 'text beside the staves read as voice names that cannot be right there'), 'What is each staff, top to bottom?'),
    'no words': (no_words, 'Mez has notes but no words'),
    'one staff': (one_staff, 'is one staff alone, right under system'),
    'set aside': (aside, 'Is it music of the piece?'),
    'tempo': (no_tempo, 'No tempo number was read at the beginning'),
    'percussion': (drum, 'left silent, its marks do not fill the bar'),
}
# the rules that put something to the user in another place than questions.py: the list of bars to check, and what the export says it did not do
ELSEWHERE = dict.fromkeys(('cut-short', 'drum-rest', 'length-other', 'other-reading', 'past-end', 'not-filled', 'reading-gap'), 'review.py') | {'order-bound': 'playing_order.py'}
ALL = CASES | KINDS


def kinds():
    """every kind of question the program can make: the dicts with a kind and a note"""
    out = set()
    for f in glob.glob(os.path.join(PIPE, '*.py')):
        for x in ast.walk(ast.parse(open(f, encoding='utf8').read())):
            if isinstance(x, ast.Call) and getattr(x.func, 'id', '') == 'dict':
                kw = {k.arg: k.value for k in x.keywords}
                if {'kind', 'note', 'system'} <= set(kw) or {'kind', 'note', 'slot'} <= set(kw):
                    v = kw['kind']; out |= {c.value for c in ([v.body, v.orelse] if isinstance(v, ast.IfExp) else [v]) if isinstance(c, ast.Constant)}
    return out


def test_every_rule_that_asks_has_a_case():
    asks = {n for n, r in rules.REGISTRY.items() if r.makes == 'prompt'}
    assert asks == set(CASES) | set(ELSEWHERE) and not set(CASES) & set(ELSEWHERE)
    for name, f in ELSEWHERE.items():           # it is used there, and not by the programs that make the questions
        assert f"'{name}'" in open(os.path.join(PIPE, f), encoding='utf8').read() and f"'{name}'" not in open(os.path.join(PIPE, 'questions.py'), encoding='utf8').read()


@pytest.mark.parametrize('name', ALL)
def test_each_alone_comes_to_the_page(tmp_path, monkeypatch, name):
    p = Piece(1); put, text = ALL[name]; put(p, 1); md, qs = p.ask(tmp_path, monkeypatch)
    assert text in md and qs


def test_the_picture_of_a_notice_frames_the_words(tmp_path, monkeypatch):
    p = Piece(1); CASES['repeat-on-its-own'][0](p, 1); q, = p.ask(tmp_path, monkeypatch)[1]; img = cv2.imread(str(tmp_path / 'out' / q['image']))
    assert ((img[:, :, 2] > 200) & (img[:, :, 1] < 60)).any()


def test_all_of_them_in_one_piece_come_to_the_page(tmp_path, monkeypatch):
    p = Piece(len(ALL))
    for n, (put, _) in enumerate(ALL.values(), 1):
        put(p, n)
    md, qs = p.ask(tmp_path, monkeypatch); assert [n for n, (_, text) in ALL.items() if text not in md] == []
    assert {q['kind'] for q in qs} == kinds()


def test_a_name_in_a_question_has_one_meaning(tmp_path, monkeypatch):
    """the fields of the questions: each holds one sort of thing, whatever the question"""
    p = Piece(len(ALL))
    for n, (put, _) in enumerate(ALL.values(), 1):
        put(p, n)
    sorts = {}
    for q in p.ask(tmp_path, monkeypatch)[1]:
        for k, v in q.items():
            if v not in ([], None):
                sorts.setdefault(k, set()).add(type(v).__name__ + (f' of {type(v[0]).__name__}' if isinstance(v, list) else ''))
    assert {k: v for k, v in sorts.items() if len(v) > 1} == {}


# what stands for a number in a line that is to be filled in -> a number that fits the page of Piece
FILL = ((r'\bbeat M\b', 'beat 3'), (r'\bA-B\b', '2-3'), (r'\bA\+B\b', '1+2'), (r'\bpage P\b', 'page 1'), (r'\bstaff K\b', 'staff 1'), (r'\bbars A-', 'bars 6-'), (r'(?<=\d-)M\b', '3'), (r'\bxN\b', 'x2'), (r'\brest N bars\b', 'rest 4 bars'), (r'= N\b', '= 60'), (r'\btempo NOTE\b', 'tempo half'),
        (r'\bback to bar N\b', 'back to bar 2'), (r'\bstop at bar M\b', 'stop at bar 4'), (r'\bbar N\b', 'bar 2'), (r'\b(\d)=\?', lambda m: m.group(1) + '=' + 'SATB'[int(m.group(1)) - 1]), (r'^(p\d+\.s\d+): \?', r'\1: T'))
A_FORM = re.compile(r'"((?:after |before )?(?:bars?|page|pages|repeat|leave out|tempo|L\d+:) [^"]*)"')


def lines_shown(md):
    """every line of a question or a notice that says how an answer is written, those to copy, those to fill in and those named in a sentence, filled in"""
    md = md.split('## How to answer')[0].split('## What was read')[0]
    out = [x for block in re.findall(r'(?s)```text\n(.*?)```', md) for x in block.strip().split('\n')] + A_FORM.findall(' '.join(re.sub(r'(?s)```.*?```', ' ', md).split()))
    for a, b in FILL:
        out = [re.sub(a, b, x) for x in out]
    return [x for x in dict.fromkeys(out) if x != '?' and re.search(r'\d', x)]


def handed_in(root, monkeypatch, capsys, line):
    """the line as the whole answer, no model there -> (whether the model was asked, what the user is told)"""
    asked = []; monkeypatch.setattr(answer, 'done_now', lambda *a: []); monkeypatch.setattr(answer.guide, 'ask', lambda *a, **k: asked.append(a) or dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[], forms=[]))
    (root / 'answers.json').unlink(missing_ok=True); monkeypatch.setattr(sys, 'argv', ['answer.py', str(root / 'job.json'), line]); capsys.readouterr(); answer.main(); return bool(asked), capsys.readouterr().out


def unsure_tempo(p, n):
    p.tempos[:] = [[1, 0, 0, 68]]; p.voices[p.at(n)].setdefault('evidence', {})['tempo'] = [dict(x=1, kind='mark', bpm=68.0, printed=68, unit='1', col=0, unit_unsure=True)]


NO_LINE = {'repeat-on-its-own', 'percussion'}         # nothing to answer; right or wrong, and that is told in other words


@pytest.mark.parametrize('name', [*ALL, 'tempo of an unknown note'])
def test_every_line_a_question_shows_is_taken_without_the_model(tmp_path, monkeypatch, capsys, name):
    p = Piece(1); (unsure_tempo if name not in ALL else ALL[name][0])(p, 1); p.ask(tmp_path, monkeypatch)
    (tmp_path / 'work' / 'staves.json').write_text(json.dumps({'1': [dict(lines=[st['top']]) for s in p.systems for st in s['staves']] + [dict(lines=[1250])]}))
    lines = lines_shown((tmp_path / 'out' / 'questions.md').read_text()); assert bool(lines) == (name not in NO_LINE)
    for x in lines:
        asked, said = handed_in(tmp_path, monkeypatch, capsys, x); assert not asked and 'NOT ' not in said, (x, said)
        assert questions.read_answers(str(tmp_path / 'job.json'))[1] == [], x


def test_no_example_at_the_end_of_the_page_needs_the_model(tmp_path, monkeypatch, capsys):
    """a bar that is not in this piece is told, but the line is read as it stands"""
    p = Piece(1); no_tempo(p, 1); p.row(1, 1, 'S A T B'); p.ask(tmp_path, monkeypatch); (tmp_path / 'work' / 'staves.json').write_text(json.dumps({'1': [dict(lines=[st['top']]) for s in p.systems for st in s['staves']]}))
    lines = [x for l in questions.GENERAL for x in re.findall(r'`([^`]+)`', l) if x not in NOT_WHOLE]; assert len(lines) > 20
    assert [x for x in lines if handed_in(tmp_path, monkeypatch, capsys, x)[0]] == []


NOT_WHOLE = {'len dotted quarter', 'left hand', 'with repeats', 'sounds as written', 'the 1st and 3rd time', 'the last time', 'page 2 system 3 bar 1'}         # part of another form
