"""One answer puts systems together or cuts one, and says something of a bar there too. That speaks of the systems as they were shown; it is not laid down, and the
reply says so at once. (It said what the files would do, "all voices slow down there", and only later that the answer was not used.)"""
import json, os, re, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, places, system_cuts as Y  # noqa: E402
from test_forms_take_effect import CHINESE, PLACED, SHOWN, drawn  # noqa: E402,F401

ACTS = {'page 1 systems 1+2 are one system': {'p1.s0', 'p1.s1'}, '第 2 頁第 1、2 系統是同一個系統': {'p2.s0', 'p2.s1'}, 'page 2 system 2 is two systems, the first has 1 staff': {'p2.s1'}}
FORMS = {**SHOWN, **CHINESE}
OF_PLACES = [x for x, (_, line) in FORMS.items() if re.search(r'\bbars? \d|repeat \d|p(?:age )?\d+ s(?:ystem )?\d|小節|頁第', line) and not re.search(r'one system|two systems|同一個系統|兩個系統', line)]
LATE = 'is NOT used this time and changes nothing'


def handed(drawn, capsys, first, line):
    """-> (the answers kept but the words themselves, the lines of the reply)"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
    if first:
        drawn.step(answer.main, first); drawn.read()
    capsys.readouterr(); drawn.step(answer.main, line); d = json.loads((drawn.root / 'answers.json').read_text()); d.pop('said'); d.pop('confirmed')
    return d, [x for x in capsys.readouterr().out.split('\n') if x.strip()]


def of(d):
    return {k: (json.dumps(v, sort_keys=True), {places.system_of(x) for x in at}) for k, (v, at) in places.entries(d).items()}


@pytest.fixture(scope='module')
def alone():
    return {}


@pytest.mark.parametrize('shown', OF_PLACES)
@pytest.mark.parametrize('placed', [False, True])
def test_every_form_that_names_a_bar_or_a_system(drawn, capsys, alone, shown, placed):  # noqa: F811
    if placed and shown not in PLACED:
        return
    first, line = FORMS[shown]; line = PLACED[shown] if placed else line; hit = 0
    before = of(handed(drawn, capsys, first, 'tempo 90')[0]); after = of(handed(drawn, capsys, first, line)[0]); mine = {k for k in {*before, *after} if before.get(k) != after.get(k)}; at = set().union(*((after.get(k) or before[k])[1] for k in mine)); assert at
    for act, others in ACTS.items():
        if (first, act) not in alone:
            alone[first, act] = handed(drawn, capsys, first, act)
        d, told = handed(drawn, capsys, first, f'{act}\n{line}'); d0, told0 = alone[first, act]; late = [x for x in told if LATE in x]
        if at & others and first and not mine & {*after} and not late:          # it takes back what names that system; its own words name another
            assert shown in ('after bar 72 no jump', '第 72 小節後不跳') and any('NOT APPLIED' in x for x in told)
        elif at & others:
            hit += 1; assert d == d0 and len(late) == 1 and [x for x in told if x not in late] == told0 and f'"{line}"' in late[0], told          # as if it had not been said, but that this is told
        elif not {places.system_of(x)[:3] for x in at} & {x[:3] for x in others}:
            assert not late and {k: v for k, v in of(d).items() if k in mine} == {k: v for k, v in after.items() if k in mine}, told
        else:
            assert not late and (of(d) != of(d0) or not mine & {*after} or first and any('NOT APPLIED' in x for x in told)), told          # what it takes back, or builds on, is taken back by the other, and the reply says it cannot be done
    assert hit


@pytest.mark.parametrize('line', ['bar 11 beat 3 has a fermata', 'bar 11 is 3 beats long', '第 11 小節第 3 個音 S 刪掉'])
def test_said_again_after_the_next_run_it_is_the_same_as_in_two_answers(drawn, capsys, line):  # noqa: F811
    """page 2, two systems of four bars that become one: bar 11 stays bar 11"""
    act = 'page 2 systems 1+2 are one system'; two, _ = handed(drawn, capsys, act, line); assert places.entries(two)
    d, _ = handed(drawn, capsys, f'{act}\n{line}', line); assert d == two and places.in_force(d, str(drawn.root / 'work'))[1] == {}


def systems(*pages):
    return [dict(page=p, system=pages[:i].count(p), ncol=4, staves=[]) for i, p in enumerate(pages)]


@pytest.mark.parametrize('line, taken', [
    ('bar 12 is 3 beats long', True), ('bar 13 is 3 beats long', False), ('bars 10-14 are 3 beats long', False), ('bars 10 to 22 have no fermata', False), ('bars 5, 14 are 3 beats long', False), ('bar 21 swap S', True),
    ('repeat 10-22 x3', True), ('repeat 14-22 x3', False), ('after bar 22 go back to bar 14', False), ('after bar 24 go back to bar 1, after bar 14 go to bar 22', False), ('leave out bars 6-7 and 17-18', False), ('leave out bars 6-22', True),
    ('S sings bars 10-22 only the last time', True), ('S sings bars 14-15 only the last time', False), ('S 第 10-22 小節每次都唱', True), ('第 10-22 小節是 3 拍', False), ('第 5、14 小節沒有延長記號', False), ('第 5 小節和第 14 小節沒有延長記號', False),
    ('after bar 22, 16 bars of rest', True), ('after bar 10 rest 16 bars', True), ('第 22 小節是 16 小節休止', True), ('bar 12 note 14 A set G4', True), ('tempo half = 14', True), ('bar 3: T, B, 14', True), ('bars 5 and 14 beats', True), ('measures 12 and 14 are loud', False),
    ('page 2 system 1 staff 1 is A', True), ('page 2 system 3 staff 1 is A', False), ('p2 s2 staff 1 is A', False), ('第 2 頁第 3 系統第 1 行是 A', False), ('page 3 system 2 has 5 bars', True), ('page 12 system 2 has 5 bars', True), ('p. 2 s. 3 bar 1 is 2 beats long', False), ('p. 1 s. 1 bar 1 is 2 beats long', True), ('leave out page 2 system 1 bar 1', True), ('略過第 6-22 小節', True), ('第 10-22 小節是第一結尾', True), ('bars 10-22 are the first ending', True), ('m. 14 is 3 beats long', False), ('mm. 14 and 15 are 3 beats long', False), ('leave out bar 9, and 14', False), ('bar 10 to bar 22 are 3 beats long', False), ('leave out page 1 system 1 bar 1 - page 2 system 3 bar 4', False), ('第 2 頁第 1 系統第 1 小節是 3 拍', True), ('第 2 頁第 3 系統第 1 小節是 3 拍', False)])
def test_which_bars_and_systems_are_other_ones(line, taken):
    """page 2 has bars 9-20 in three systems; its second is put together with the third, or cut: bars 13-20"""
    told, rest = Y.later(line, systems(1, 1, 2, 2, 2, 3), {2: 2}); assert (told == []) is taken and rest == (line if taken else '\n')


def test_the_rest_of_the_answer_is_taken():
    told, rest = Y.later('bar 5 is 3 beats long. bar 14 is 1.5 beats long. bar 22 swap S.\n第 13 小節是 3 拍；yes', systems(1, 1, 2, 2, 2, 3), {2: 2})
    assert re.sub(r'\s+', ' ', rest) == 'bar 5 is 3 beats long. bar 22 swap S. yes' and [x.split('" ')[0] for x in told] == ['"bar 14 is 1.5 beats long.', '"第 13 小節是 3 拍']
    assert told[0].startswith('"bar 14 is 1.5 beats long." is NOT used this time and changes nothing: this answer also puts systems together or apart, so the systems of page 2 from system 2 on are counted anew')
    assert Y.later('bar 3 is 3 beats long and page 3 system 1 staff 1 is A', systems(1, 1, 2, 3), {3: 1, 1: 1})[0][0].count('page 1 from system 1 on and page 3 from system 1 on') == 1
    assert Y.later('leave out page 2 system 1 bar 1', systems(1, 1, 2), {1: 1})[0] == []          # its first bar, not bar 1 of the piece
    assert Y.later('bar 14 is 3 beats long', systems(1, 1, 2, 2, 2, 3), {}) == ([], 'bar 14 is 3 beats long')


def test_a_system_further_down_the_page_is_another_one_too():
    """after two above it became one it has another place on the page: an answer about it, kept by place, does not fit"""
    st = lambda *tops: [[t, t + 40] for t in tops]; shape = lambda n, *tops: dict(bars=4, staves=st(*tops), read='', number=n)
    was = {'p2.s0': shape(1, 100, 180), 'p2.s1': shape(2, 300, 380), 'p2.s2': shape(3, 500, 580)}; now = {'p2.s0': shape(1, 100, 180, 300, 380), 'p2.s1': shape(2, 500, 580)}
    assert all(places.misfit({}, [f'{s}.b0'], now, {s: was[s]}) for s in was)
    below = {'p2.s0': shape(1, 100, 180), 'p2.s1': shape(2, 300, 380, 500, 580)}; assert [s for s in was if places.misfit({}, [f'{s}.b0'], below, {s: was[s]})] == ['p2.s1', 'p2.s2']


def test_the_first_of_two_on_a_page_counts():
    anew = {}; Y.from_here(anew, 2, 3); Y.from_here(anew, 2, 1); Y.from_here(anew, 2, 2); Y.from_here(None, 2, 1); assert anew == {2: 1}


def test_a_bar_named_in_words_only(drawn, capsys, monkeypatch):  # noqa: F811
    """what is left for the model comes back as a form, and that is held against the systems too"""
    got = iter([dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=['the ninth bar lasts 3 beats'], percussion=[]), dict(forms=[dict(part=1, form='bar 9 is 3 beats long')])])
    monkeypatch.setattr(answer, 'ask_model', lambda *a: next(got)); d, told = handed(drawn, capsys, '', 'page 2 systems 1+2 are one system\nthe ninth bar lasts 3 beats')
    assert not d.get('lengths') and d['unclear'] == [] and [x for x in told if LATE in x and '-> "bar 9 is 3 beats long"' in x], told


def test_what_the_model_writes_goes_the_same_way():
    ss = [dict(page=1, system=k, ncol=4, staves=[dict(bars=[])]) for k in range(2)]; out = {}; ask = lambda *a: dict(forms=[dict(part=1, form='bar 5 is 3 beats long')])
    told, left = answer.in_forms(['the fifth bar lasts 3 beats'], 'the fifth bar lasts 3 beats', [], ss, dict(voices=['S'], systems=[]), out, ask, {1: 2})
    assert left == [] and out == {} and len(told) == 1 and told[0].startswith('"the fifth bar lasts 3 beats" -> "bar 5 is 3 beats long" is NOT used this time')
