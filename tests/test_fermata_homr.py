"""fermata-homr: a fermata homr read goes with the agreed notes where Audiveris's reading was taken; then the staves vote."""
import collections, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import corrections, rules

e = lambda on, fermata=False, rest=False: dict(onset=str(on), dur='2', rest=rest, pitches=[] if rest else [['C', 0, 4]],
                                               ties=[] if rest else [False], fermata=fermata, voice=1)


def staff(homr, taken, status='agree', source='audiveris'):
    return dict(bars=[dict(L='4', status=status, source=source, a=[dict(x) for x in taken], h=homr, events=[dict(x) for x in taken])])


def kept(*staves):
    s = dict(page=1, system=0, ncol=1, staves=list(staves)); corrections.tidy(s)
    return [[bool(x.get('fermata')) for x in st['bars'][0]['events']] for st in staves]


PLAIN = [e(0), e(2)]


def test_the_fermata_homr_read_is_kept_on_its_note():
    assert kept(staff([e(0), e(2, True)], PLAIN)) == [[False, True]]


def test_over_a_rest_as_well_but_not_from_a_rest_to_a_note():
    assert kept(staff([e(0), e(2, True, True)], [e(0), e(2, rest=True)])) == [[False, True]]
    assert kept(staff([e(0), e(2), e(2, True, True)], PLAIN)) == [[False, False]]


@pytest.mark.parametrize('status, source', [('prior', 'audiveris'), ('rule-length', 'audiveris')])
def test_not_where_the_engines_differ(status, source):
    assert kept(staff([e(0), e(2, True)], PLAIN, status, source)) == [[False, False]]


def test_the_vote_of_the_staves_still_decides():
    one = staff([e(0), e(2, True)], PLAIN)
    assert kept(one, staff(PLAIN, PLAIN), staff(PLAIN, PLAIN)) == [[False, False]] * 3


def test_it_counts_in_the_vote_for_the_fermatas_already_there():
    # one of three staves alone would be dropped; with the one homr read there are two of three
    has = staff(PLAIN, [e(0), e(2, True)])
    assert kept(has, staff([e(0), e(2, True)], PLAIN), staff(PLAIN, PLAIN)) == [[False, True], [False, True], [False, False]]


def test_without_the_rule_nothing_is_carried_over(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'fermata-homr'})
    assert kept(staff([e(0), e(2, True)], PLAIN)) == [[False, False]]


def test_only_what_it_adds_is_counted():
    # the note that has its fermata already is not counted again
    s = dict(page=1, system=0, ncol=1, staves=[staff([e(0, True), e(2, True)], [e(0, True), e(2)])])
    assert corrections.tidy(s)['fermata from homr'] == 1
