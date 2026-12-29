"""After two systems are said to be one, or one to be two, the run lists what is otherwise now. Here that list is held against what comes out: the files in out/midi
and the names in voices.json before the answer and after it. Every difference is in the list, and nothing else is."""
import collections, json, os, random, re, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, kept, system_cuts as Y  # noqa: E402
from conftest import names_of  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402, F401

LINE = re.compile(r'(.+)-(upper|lower|div\d+)')


def names(work):
    """-> {page: [[what every staff is called] of every system]}"""
    voices, fused = (json.load(open(os.path.join(work, f))) for f in ('voices.json', 'fused.json')); out = collections.defaultdict(list)
    for s, v in zip(fused['systems'], voices['systems']):
        out[s['page']].append([Y.called([r['role'], *r['voices'], [[c['col'], str(c.get('onset') or 0), c['role'], *c['voices']] for c in r.get('changes') or []]]) for r in v['staves']])
    return out


def of_files(files):
    """the names of the files -> ({voice: its lines}, the files of no voice, whether every voice has one with the percussion)"""
    tracks = {f[:-6] for f in files if f.endswith('_guide')}; lines = {t: LINE.fullmatch(t) for t in tracks}; voices = {t: set() for t in tracks if not lines[t]}
    for t, m in lines.items():
        if m:
            voices[m[1]].add(m[2])
    beat = {f'{t}_with_percussion' for t in tracks}; assert not beat & set(files) or beat <= set(files)
    return voices, set(files) - {'all'} - beat - {x for t in tracks for x in (t, t + '_guide')}, bool(beat & set(files))


def differences(before, after):
    """(files, names) twice -> all that is otherwise, each as one item"""
    (va, oa, pa), (vb, ob, pb) = of_files(before[0]), of_files(after[0]); out = {('gone', v) for v in va.keys() - vb} | {('new', v) for v in vb.keys() - va}
    out |= {('lines', v, frozenset(x)) for v, x in vb.items() if x != va.get(v, set())} | {('file gone', f) for f in oa - ob} | {('file new', f) for f in ob - oa}
    out |= {('every voice', 'gone' if pa else 'new')} if pa != pb else set()
    for p in {*before[1], *after[1]}:
        a, b = before[1].get(p, []), after[1].get(p, []); flat = [x for s in a for x in s]
        if len(flat) != sum(map(len, b)):
            out.add(('page', p)); continue
        it = iter(flat); out |= {('name', p, n, k, was, x) for n, s in enumerate(b, 1) for k, x in enumerate(s, 1) for was in [next(it)] if was != x}
    return out


def known(*sides):
    """every name there is before the answer or after it: of the voices, the instruments and the groups"""
    out = set()
    for files, _ in sides:
        voices, others, _ = of_files(files); out |= {*voices, *others}
    return out


def told(lines, names=()):
    """the list the user is given -> the same items. names: those there are (known), as a name may have a comma in it"""
    one = '|'.join([*map(re.escape, sorted(names, key=len, reverse=True)), '[^,]+']); out = set(); split = lambda x: [m[1] for m in re.finditer(rf'({one})(?:, |$)', x)]
    for l in lines:
        if m := re.fullmatch(r'No longer a voice of the piece, so it has no files any more: (.+)', l):
            out |= {('gone', v) for v in split(m[1])}
        elif m := re.fullmatch(r'New as a voice of the piece: (.+)', l):
            out |= {('new', v) for v in split(m[1])}
        elif m := re.fullmatch(r'Files that are (not made any more|made now and were not before): (.+?)(, and one of every voice with the percussion .*)?', l):
            way = 'gone' if m[1].startswith('not') else 'new'; out |= {(f'file {way}', f) for f in split(m[2])} | ({('every voice', way)} if m[3] else set())
        elif m := re.fullmatch(r'- (.+): (?:divided into (.+?) now(?:, and into .+ before)?|no longer divided into .+)', l):
            out.add(('lines', m[1], frozenset(split(m[2]) if m[2] else ())))
        elif m := re.fullmatch(r'- page (\d+): (?:system|no systems).*', l):
            out.add(('page', int(m[1])))
        elif l.startswith('- page'):
            where, what = re.fullmatch(r'- (.+?): (staff .+)', l).groups()
            for page, ns in re.findall(r'page (\d+) systems? ([\d, -]+)', where):
                for r in split(ns):
                    a, _, b = r.partition('-')
                    for n in range(int(a), int(b or a) + 1):
                        out |= {('name', int(page), n, int(k), x, y) for k, x, y in re.findall(r'staff (\d+)(?: \(staff \d+ of system \d+ before\))?: (.+?) -> (.+?)(?=; staff|$)', what)}
        else:
            assert not l or l.endswith(':'), l
    return out


CUT, BACK, ONE = 'page 2 system 2 is two systems, the first has 1 staff', 'page 2 systems 2+3 are one system', 'page 1 systems 1+2 are one system'


@pytest.mark.parametrize('lines', [[CUT, BACK], [ONE, 'page 1 system 1 is two systems, the first has 2 staves'], [CUT, ONE, 'page 1 system 1 is two systems, the first has 2 staves', BACK],
                                   ['L1: S+A, T+B', CUT, ONE], ['L1: S, piano', CUT, BACK], ['L1: 1=S, 2=instrument', ONE]])
def test_all_that_changed_is_listed_and_nothing_else(drawn, lines):  # noqa: F811
    root = str(drawn.root); (drawn.root / 'answers.json').unlink(missing_ok=True); (drawn.root / 'work' / kept.FILE).unlink(missing_ok=True); many = 0

    def now():
        a = drawn.root / 'answers.json'; said = kept.check(root, None, json.loads(a.read_text()) if a.exists() else {}, go=True)[1]; there = drawn.files(); return ([f[:-4] for f in there], names(str(drawn.root / 'work'))), said
    drawn.read(); before = now()[0]
    for line in lines:
        drawn.step(answer.main, line); drawn.read(); after, said = now()
        if 'system' in line:
            said = said[:next((i for i, x in enumerate(said) if x.startswith('After ') and 'sounds otherwise' in x or x.startswith(('Nothing sounds', 'Which bars sound'))), len(said))]        # (what sounds otherwise: test_what_sounds_otherwise.py)
            end = said.index('') if '' in said else 0; assert told(said[:end], known(before, after)) == differences(before, after), said; many += len(told(said[:end]))
        before = after
    assert bool(many) == (lines != [CUT, BACK])         # with the names printed beside the staves that one changes none


def some(r):
    """a reading as kept.py notes it, by chance, and the files of it"""
    voices = r.sample(['S', 'A', 'T', 'B', 'Bar', 'S Solo', 'Tenor Solo', 'S1', 'T 2 Solo', 'Mezzo-S. 1'], r.randint(1, 5)); n = lambda v: r.choice([[], [], [f'{v}-upper', f'{v}-lower'], [f'{v}-div{k}' for k in (1, 2, 3)]])
    files = dict(lines={v: n(v) for v in voices}, percussion=r.choice([[], ['drum'], ['Hand Claps', 'Perc. 1'], ['drum', 'Tambourine, small (opt.)']]), beside=r.choice([[], ['piano'], ['instrument'], ['piano', 'instrument']]), groups=r.choice([[], ['group_1'], ['group_choir 1', 'group_the upper voices: S, A'], ['group_第一部，高音']]))
    who = lambda: r.choice([['keyboard'], ['voice', r.choice(voices)], ['voice', r.choice(voices)]]); shape = [(p, n, r.randint(1, 3)) for p in (1, 2, 3) for n in range(1, r.randint(1, 3) + 1)]
    systems = {f'page {p} system {n}': [4, [who() for _ in range(k)]] for p, n, k in shape}; pages = collections.defaultdict(list)
    for (p, _, _), (_, staves) in zip(shape, systems.values()):
        pages[p].append([Y.called(x) for x in staves])
    return dict(voices=voices, systems=systems, files=files), (names_of(files), pages)


def test_by_chance_too():
    r = random.Random(1); seen = collections.Counter()
    for _ in range(3000):
        (a, out_a), (b, out_b) = some(r), some(r); said = Y.told_of_names(a, b, {1}); want = differences(out_a, out_b); assert told(said, known(out_a, out_b)) == want, said; seen.update(x[0] for x in want)
        assert Y.told_of_names(a, a, {1}) == []
    assert min(seen[x] for x in ('gone', 'new', 'lines', 'file gone', 'file new', 'every voice', 'page', 'name')) > 100, seen


def test_where_the_files_before_are_not_known_it_says_so():
    a, b = some(random.Random(2))[0], some(random.Random(3))[0]; old = {k: v for k, v in a.items() if k != 'files'}
    assert 'kept by an earlier version' in Y.told_of_names(old, b, {1})[-2] and 'could not be worked out from the reading as it is now' in Y.told_of_names(a, dict(b, files=None), {1})[-2]
    assert 'could not be worked out from the reading before this one' in Y.told_of_names(dict(a, files=None), b, {1})[-2]


def test_where_the_files_cannot_be_worked_out_the_run_goes_on_and_says_that_they_are_not_known(drawn, monkeypatch):  # noqa: F811
    import export
    root = str(drawn.root); path = drawn.root / 'answers.json'; path.unlink(missing_ok=True); (drawn.root / 'work' / kept.FILE).unlink(missing_ok=True); drawn.known.clear(); drawn.read()
    look = lambda **k: kept.check(root, None, json.loads(path.read_text()) if path.exists() else {}, **k); look(go=True); drawn.step(answer.main, ONE); drawn.read(); build = export.build
    monkeypatch.setattr(export, 'build', lambda *a, **k: (_ for _ in ()).throw(IndexError('list index out of range'))); on, said = look(go=True); assert on and any(x.startswith('Which other files change is not known: they could not') for x in said)
    assert 'IndexError: list index out of range' in (drawn.root / 'run.log').read_text(); monkeypatch.setattr(export, 'build', build); assert look(go=True)[0]


def test_how_it_is_said():
    v = lambda *x: ['voice', *x]; files = lambda **k: dict(dict(lines={}, percussion=[], beside=[], groups=[]), **k)
    a = dict(voices=['S', 'A', 'T'], systems={'page 1 system 1': [4, [v('S'), v('A')]], 'page 1 system 2': [4, [v('S'), v('T', [[1, '0', 'voice', 'A']])]]}, files=files(lines=dict(S=['S-upper', 'S-lower'], A=['A-upper', 'A-lower'], T=[]), beside=['piano']))
    b = dict(voices=['S', 'A', 'T'], systems={'page 1 system 1': [4, [v('S'), v('S'), v('A'), v('T', [[2, '0', 'voice', 'A']])]]}, files=files(lines=dict(S=[], A=['A-div1', 'A-div2', 'A-div3'], T=['T-upper', 'T-lower']), percussion=['drum']))
    assert Y.told_of_names(a, b, {1}) == ['After your answer about the systems of page 1 these staves are called otherwise (before -> now):',
        '- page 1 system 1: staff 2: A -> S; staff 3 (staff 1 of system 2 before): S -> A; staff 4 (staff 2 of system 2 before): T (in some bars A), but the names change at another place in the system',
        'These voices divide otherwise now; each line has files of its own:', '- S: no longer divided into upper, lower', '- A: divided into div1, div2, div3 now, and into upper, lower before', '- T: divided into upper, lower now',
        'Files that are not made any more: piano, all_with_accompaniment', 'Files that are made now and were not before: drum, all_with_percussion, and one of every voice with the percussion (its name with _with_percussion)', '']


@pytest.mark.parametrize('answers, lines, groups', [
    ({}, dict(S=['S-upper', 'S-lower'], T=[]), []), (dict(unpitched='S'), dict(S=[], T=[]), []), (dict(groups=dict(both=['S', 'T'], none=['Z'])), dict(S=['S-upper', 'S-lower'], T=[]), ['group_both']),
    (dict(rests={'p1.s0.b0': dict(after=2)}), dict(S=['S-upper', 'S-lower'], T=[]), []), ('bar 9 note 1 T add E4\nbar 9 note 2 T add E4\nbar 9 note 3 T add E4\nbar 10 note 1 T add E4', dict(S=['S-upper', 'S-lower'], T=[]), []),
    ('L1: S, piano', dict(S=['S-upper', 'S-lower']), []), ('L1: 1=S, 2=instrument', dict(S=['S-upper', 'S-lower']), [])])
def test_the_files_foretold(drawn, answers, lines, groups):  # noqa: F811
    """held against the files that are made in conftest.py, as after every other test that makes them"""
    path = drawn.root / 'answers.json'; path.unlink(missing_ok=True); (drawn.root / 'work' / kept.FILE).unlink(missing_ok=True); drawn.known.clear(); drawn.read()
    if isinstance(answers, str):
        drawn.step(answer.main, answers)
    else:
        path.write_text(json.dumps(answers))
    drawn.files(); look = lambda **k: kept.check(str(drawn.root), None, json.loads(path.read_text()), **k) and json.loads((drawn.root / 'work' / kept.FILE).read_text())['reading']['files']
    assert look() == dict(lines=lines, percussion=[], beside=['piano'] if 'piano' in answers else ['instrument'] if 'instrument' in answers else [], groups=groups)
    if not answers:
        assert look(unpitched='S')['lines'] == dict(S=[], T=[])          # the option of the run
        assert look(unpitched='X') is None                               # there is no such voice: the export says so, and nothing fails here


def test_the_lines_foretold_are_worked_out_from_the_same_notes(drawn, monkeypatch):  # noqa: F811
    """a voice that sings bars only some of the times they are played, and the number of lines the piece had as read"""
    import export
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.known.clear(); drawn.read(); drawn.step(answer.main, 'repeat 3-6 x3\nS sings bars 3-4 only the last time\nbar 9 note 1 T add E4'); drawn.read()
    given, tracks = [], export.tracks_of; monkeypatch.setattr(export, 'tracks_of', lambda parts, *a: given.append((parts, *a[4:])) or tracks(parts, *a))
    drawn.step(export.main, '--no-audio'); kept.reading(str(drawn.root / 'work'), None, json.loads((drawn.root / 'answers.json').read_text()))
    full = [g for g in given if len(g) == 4 and g[3]]; assert len(full) == 3 and full[0] == full[1] == full[2]          # the files made, what conftest.py holds against them, and what is kept


@pytest.mark.parametrize('line, item', [
    ('- S Solo: divided into div1, div2 now, and into div1, div2, div3 before', ('lines', 'S Solo', frozenset({'div1', 'div2'}))), ('- Tenor Solo: no longer divided into upper, lower', ('lines', 'Tenor Solo', frozenset())),
    ('- T 2 Solo: divided into upper, lower now', ('lines', 'T 2 Solo', frozenset({'upper', 'lower'}))), ('New as a voice of the piece: Mezzo-S. 1', ('new', 'Mezzo-S. 1')),
    ('Files that are not made any more: Tambourine, small (opt.)', ('file gone', 'Tambourine, small (opt.)')), ('- page 2 system 1: staff 1 (staff 2 of system 3 before): S Solo -> Tenor Solo', ('name', 2, 1, 1, 'S Solo', 'Tenor Solo'))])
def test_the_list_is_read_whatever_the_names_are(line, item):
    assert told([line], {'Tambourine, small (opt.)', 'Tambourine'}) == {item}
