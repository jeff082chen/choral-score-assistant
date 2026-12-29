"""One answer puts systems together or cuts one, and says something of a bar there too. That speaks of the systems as they were shown; it is not laid down, and the
reply says so at once. (It said what the files would do, "all voices slow down there", and only later that the answer was not used.)"""
import json, os, re, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, kept, places, playing_order, questions, system_cuts as Y  # noqa: E402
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


# ---- bars behind the page: they get other numbers, and what is said of them holds where it was said
JOIN, CUT = 'page 1 systems 1+2 are one system', 'page 1 system 2 is two systems, the first has 1 staff'
BEHIND = ['bar {0} beat 3 has a fermata', 'bar {0} is 3 beats long', 'bar {0} note 3 S drop', 'leave out bar {0}', 'repeat {0}-{1} x3', 'repeat {0}-{1} x2\nS sings bars {0}-{1} only the last time', 'before bar {0} rest 2 bars']


def stand(drawn, *lines):
    (drawn.root / 'answers.json').unlink(missing_ok=True); (drawn.root / 'work' / kept.FILE).unlink(missing_ok=True); drawn.read()
    for x in lines:
        drawn.step(answer.main, x); drawn.read()
    d = json.loads((drawn.root / 'answers.json').read_text()); [d.pop(k) for k in ('said', 'confirmed')]; return d, drawn.files()


@pytest.mark.parametrize('act, less', [(JOIN, 4), (CUT, -4)])
@pytest.mark.parametrize('line', BEHIND)
def test_what_is_said_of_a_later_page_sounds_in_the_bar_that_was_meant(drawn, act, less, line):  # noqa: F811
    """bar 11 is the third of page 2; put together or cut on page 1 it is bar 7 or 15. Said in one answer by the old number, or after it by the new: the same files"""
    one = stand(drawn, f'{act}\n{line.format(11, 12)}'); two = stand(drawn, act, line.format(11 - less, 12 - less)); assert one == two
    wrong = stand(drawn, act, line.format(11 - less - 1, 12 - less - 1))[1]; assert one[1] != stand(drawn, act)[1] and one[1] != wrong


@pytest.mark.parametrize('act', [JOIN, CUT, 'page 1 system 2 has 5 bars'])
def test_no_number_of_bars_is_said_that_is_not_known(drawn, capsys, act):  # noqa: F811
    d, told = handed(drawn, capsys, '', f'{act}\nbefore bar 11 rest 2 bars'); assert d['rests'] == {'p2.s0.b2': dict(before=2)} and not any('now has' in x for x in told)
    assert len([x for x in told if playing_order.BY_THE_OLD in x]) == 1 and ('The numbers of bars in this reply are the old ones' in '\n'.join(told)) is (act != 'page 1 system 2 has 5 bars')


@pytest.mark.parametrize('act', [JOIN, CUT])
def test_by_which_numbers_the_reply_speaks(drawn, capsys, act):  # noqa: F811
    told = handed(drawn, capsys, '', act)[1]; assert [x.strip() for x in told if 'counted anew' in x] == ['the systems of page 1 and the bars from there on are counted anew after this. ' + playing_order.BY_THE_OLD + '. The numbers of bars in this reply are the old ones']
    assert Y.by_the_old({}) == [] and Y.by_the_old({3: 1, 1: 2})[0].startswith('the systems of pages 1 and 3 and the bars')


def spoken(monkeypatch, bars):
    monkeypatch.setattr(answer, 'ask_model', lambda *a, **k: dict(voices=[dict(voice='T', kind='rhythm without pitch', group='', bars=bars, timbre='')], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[], percussion=[]))


@pytest.mark.parametrize('act', [JOIN, CUT])
def test_a_range_kept_by_number_is_not_laid_down_with_it(drawn, capsys, monkeypatch, act):  # noqa: F811
    spoken(monkeypatch, '9-10'); d, told = handed(drawn, capsys, '', f'{act}\nT bars 9-10 are spoken'); assert not d.get('unpitched') and not (d['voices'].get('T') or {}).get('bars')
    late = [x for x in told if LATE in x]; assert len(late) == 1 and '"T: rhythm without pitch, bars 9-10" is NOT used' in late[0] and 'sounds as a drum' not in '\n'.join(told)
    monkeypatch.setattr(answer, 'ask_model', lambda *a, **k: dict(voices=[dict(voice='T', kind='not mentioned', group='', bars='9-10', timbre='')], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[], percussion=[]))
    assert not any('T:' in x and LATE in x for x in handed(drawn, capsys, '', f'{act}\nthe basses hum')[1])          # nothing was said of T
    spoken(monkeypatch, ''); d, told = handed(drawn, capsys, '', f'{act}\nT is spoken'); assert d['unpitched'] == 'T' and not any(LATE in x for x in told)          # all of its bars: no number


def look(drawn, **k):
    return kept.check(str(drawn.root), '1-2', questions.load_answers(drawn.job), **k)


def written_before(drawn, monkeypatch, bars, *then):
    """the range is kept and passed; then another answer comes, and the run goes on as run.py --answer ... --go does"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); (drawn.root / 'work' / kept.FILE).unlink(missing_ok=True); drawn.read(); look(drawn, go=True)
    spoken(monkeypatch, bars); drawn.step(answer.main, f'T bars {bars} are spoken'); drawn.read(); assert look(drawn, go=True, answered=True) == (True, [])
    for x in then:
        drawn.step(answer.main, x); drawn.read()
    return look(drawn, go=True, answered=True)


@pytest.mark.parametrize('act, now', [(JOIN, '5-6'), (CUT, '13-14')])
def test_a_range_kept_before_goes_with_its_bars_and_the_new_numbers_are_said(drawn, monkeypatch, act, now):  # noqa: F811
    yes, said = written_before(drawn, monkeypatch, '9-10', act); line = f'unpitched T: your answer said bars 9-10. The same bars are counted {now} now, and the answer is used for them'
    assert yes and line in [x.replace('voice T', 'unpitched T') for x in said]
    assert questions.load_answers(drawn.job)['unpitched'] == 'T:9-10' and questions.answers_in_force(drawn.job, str(drawn.root / 'work'))['unpitched'] == f'T:{now}'
    assert line in [x.replace('voice T', 'unpitched T') for x in look(drawn, go=True)[1]]          # the file still says the old numbers, so it is said again


@pytest.mark.parametrize('act, now', [(JOIN, '7-10'), (CUT, '15-18')])
def test_with_rests_in_the_same_answer_the_numbers_are_the_right_ones(drawn, monkeypatch, act, now):  # noqa: F811
    """bars 11 and 12 as they were; the two bars of rest the user puts in between them are the user's own, and no bars that were not there"""
    yes, said = written_before(drawn, monkeypatch, '11-12', f'{act}\nbefore bar 12 rest 2 bars'); assert yes and any(f'said bars 11-12. The same bars are counted {now} now' in x for x in said)


def test_a_system_that_only_has_the_name_of_another_is_another(drawn, monkeypatch):  # noqa: F811
    """page 1 system 1 is cut: bars 5-8 have the names of its lower half now, and the numbers fit by chance. They are the bars of the system under it, 9-12 now"""
    yes, said = written_before(drawn, monkeypatch, '5-8', 'page 1 system 1 is two systems, the first has 1 staff'); assert yes and any('said bars 5-8. The same bars are counted 9-12 now' in x for x in said)


def test_bars_of_a_system_that_is_cut_are_not_there_any_more(drawn, monkeypatch):  # noqa: F811
    yes, said = written_before(drawn, monkeypatch, '1-4', 'page 1 system 1 is two systems, the first has 1 staff'); line = next(x for x in said if ' T: bars 1-4. ' in x)
    assert not yes and 'What was bar 1 (page 1 system 1 bar 1) is not found where it was on the page, nor are 3 more of them. Please look at the numbers' in line and 'counted' not in line
    assert line in look(drawn)[1] and line in look(drawn)[1]          # it is held against the systems of then, not those shown last
    for _ in range(2):          # seen, it is let stand; what sounds otherwise is told as long as the answer is there
        yes, said = look(drawn, go=True); assert yes and not any('1-4' in x or 'by number' in x for x in said) and said[0].startswith('After your answer about the systems of page 1 this sounds otherwise')


@pytest.mark.parametrize('rests, yes, says', [('before bar 11 rest 2 bars\n', False, 'say it again'), ('', True, 'said bars 13-14. The same bars are counted 12-13 now')])
def test_no_number_where_the_answer_counted_the_range_anew_already(drawn, monkeypatch, rests, yes, says):  # noqa: F811
    """rests and another number of bars in one answer: the range is written by a count nobody has seen"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); (drawn.root / 'work' / kept.FILE).unlink(missing_ok=True); drawn.read(); look(drawn, go=True); work = drawn.root / 'work'
    spoken(monkeypatch, '13-14'); drawn.step(answer.main, rests + 'T bars 13-14 are spoken'); f = json.loads((work / 'fused.json').read_text()); g = json.loads((work / places.FILE).read_text())
    next(s for s in f['systems'] if places.slot(s) == 'p1.s1')['ncol'] = 3; g['p1.s1'].update(bars=3, on_page=dict(g['p1.s1']['on_page'], bars=g['p1.s1']['on_page']['bars'][:3]))
    (work / 'fused.json').write_text(json.dumps(f)); (work / places.FILE).write_text(json.dumps(g)); on, said = look(drawn, go=True, answered=True); line = next(x for x in said if 'voice T: ' in x and 'bars' in x)
    assert on is yes and says in line and ('are counted' in line) is yes and questions.load_answers(drawn.job)['unpitched'] == ('T:15-16' if rests else 'T:13-14')


@pytest.mark.parametrize('page', [1, 2])
@pytest.mark.parametrize('some', ['page 2 system 1 staff 1 bars 10-11 are S Solo', 'page 2 system 1 staff 1 bars 10-11 are S Solo\npage 2 system 1 staff 2 bars 9-10 are A Solo'])
def test_systems_are_cut_where_a_staff_is_another_voice_in_some_bars(drawn, some, page):  # noqa: F811
    """what is noted of a staff that changes hands inside a system can be compared, on the page of the answer and on others"""
    for x in ('answers.json', 'work/' + kept.FILE):
        (drawn.root / x).unlink(missing_ok=True)
    drawn.read(); look(drawn, go=True); drawn.step(answer.main, some); drawn.read(); assert look(drawn, go=True, answered=True)[0]
    r = json.loads((drawn.root / 'work' / kept.FILE).read_text())['reading']['systems']; assert any(isinstance(x, list) for x in r['page 2 system 1'][1][0])
    drawn.step(answer.main, f'page {page} system 1 is two systems, the first has 1 staves'); drawn.read(); _, said = look(drawn, go=True, answered=True); assert any('After your answer about the systems of page' in x for x in said)
