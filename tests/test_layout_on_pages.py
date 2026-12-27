"""The names of the staves of a layout said for several pages at once (answer.py: written_out, place_rename, said_back)."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer  # noqa: E402
from test_names_asked import piece, said  # noqa: E402

THREE, FOUR = ('S', 'A', 'T'), ('S', 'A', 'T', 'B')
PIECE = dict(rows=(THREE, THREE, FOUR, THREE, THREE), labels=())


def names(got):
    return {slot: x['staves'] for slot, x in (got.get('systems') or {}).items()}


@pytest.mark.parametrize('line', ['pages 2-4 L1: T, B, piano', 'page 2-4 L1: 1=T, 2=B, 3=piano', 'p2-4 L1: T, B, piano', 'p. 2–4, L1: T, B, piano', 'pages 2,3,4 L1: T, B, piano', 'L1 p2-4: T, B, piano',
                                  '第 2-4 頁 L1：T、B、piano', '第 2、4 頁 L1: T, B, piano', '第2到4頁的 L1: T, B, piano', 'pages 2-4 L1:\nT\nB\npiano', 'pages 2-4 L1 s1: T, B, piano'])
def test_the_line_names_the_systems_of_the_layout_on_these_pages_and_no_other(tmp_path, monkeypatch, line):
    assert names(said(tmp_path, monkeypatch, line, **PIECE)) == {f'p{p}.s0': ['T', 'B', 'piano'] for p in (2, 4)}


def test_a_system_with_another_number_of_staves_is_left_and_told(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'pages 2-4 L1: T, B, piano', **PIECE); out = capsys.readouterr().out
    assert 'p3.s0' not in names(got) and 'says nothing of the systems of another layout on the pages it names: page 3 system 1 (L2)' in out


def test_nothing_is_told_of_other_layouts_where_there_are_none_on_these_pages(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'pages 1-2 L1: T, B, piano', **PIECE); assert 'another layout' not in capsys.readouterr().out


def test_only_the_system_the_line_names_on_each_page_is_told_as_another(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'pages 2-4 L1 s1: T, B, piano', **PIECE); assert 'page 3 system 1 (L2)' in capsys.readouterr().out
    v, _ = piece(tmp_path, **PIECE); assert answer.systems_meant(dict(layout='L1', names=[], pages='2-4', systems='2'), v) == []


def test_a_system_the_line_leaves_out_by_its_number_is_not_told_as_another(tmp_path):
    v, f = piece(tmp_path, **PIECE); v['systems'][2].update(page=2, system=1); f['systems'][2].update(page=2, system=1)      # page 2: L1, below it L2
    told = lambda nums: answer.said_back(rows := answer.lines_of([dict(layout='L1', names=['T', 'B', 'piano'], pages='1-2', systems=nums)], [], f, v), answer.lay_down(rows, {}, f, v, out := {}), v, out)
    assert 'page 2 system 2 (L2)' in ' '.join(told('')) and 'another layout' not in ' '.join(told('1'))


@pytest.mark.parametrize('pages, missing', [('4-6', '6'), ('0-2', '0'), ('7-8', '7, 8')])
def test_a_page_the_piece_does_not_have_leaves_the_whole_line_unused(tmp_path, monkeypatch, capsys, pages, missing):
    got = said(tmp_path, monkeypatch, f'pages {pages} L1: T, B, piano', **PIECE); out = capsys.readouterr().out
    assert names(got) == {} and 'NOT APPLIED: this piece has no page' in out and f' {missing}, so' in out and '1 to 5' in out and not got['confirmed']


def test_pages_without_the_layout_are_told(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'pages 1-2 L2: S, A, T, piano', **PIECE); assert names(got) == {} and 'no system with layout L2' in capsys.readouterr().out


def test_a_page_without_music_inside_the_range_does_not_stop_the_line(tmp_path):
    v, _ = piece(tmp_path, **PIECE); v['systems'] = [x for x in v['systems'] if x['page'] != 3]; out = {}
    assert answer.place_rename(dict(layout='L1', names=['T', 'B', 'piano'], pages='2-4', systems=''), v, out) == (True, None) and sorted(out['systems']) == ['p2.s0', 'p4.s0']


@pytest.mark.parametrize('turned', [False, True])
def test_a_line_about_one_system_holds_over_the_pages_and_that_is_told(tmp_path, monkeypatch, capsys, turned):
    lines = ['pages 1-4 L1: T, B, piano', 'L1 p2 s1: S, A, B']; got = said(tmp_path, monkeypatch, '\n'.join(lines[::-1] if turned else lines), **PIECE); out = capsys.readouterr().out
    assert names(got) == {'p1.s0': ['T', 'B', 'piano'], 'p2.s0': ['S', 'A', 'B'], 'p4.s0': ['T', 'B', 'piano']} and 'EXCEPT page 2 system 1' in out and 'which holds over' in out


def test_the_pages_hold_over_a_line_about_the_whole_layout(tmp_path, monkeypatch):
    got = names(said(tmp_path, monkeypatch, 'pages 4-5 L1: T, B, piano\nL1: S, A, B', **PIECE)); assert got['p1.s0'] == got['p2.s0'] == ['S', 'A', 'B'] and got['p4.s0'] == got['p5.s0'] == ['T', 'B', 'piano']


def test_two_ranges_that_meet_and_differ_are_neither_used(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'pages 1-2 L1: T, B, piano\npages 2-4 L1: S, A, B', **PIECE); assert names(got) == {} and 'do not say the same. Neither is used' in capsys.readouterr().out
