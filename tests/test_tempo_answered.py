"""The tempo of the beginning as an answer writes it out (tempos.py): the note it counts and the number, taken without the local model."""
import json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import tempos  # noqa: E402
from test_letters_left_in import heard  # noqa: E402


@pytest.mark.parametrize('said,quarters', [
    ('tempo 72', 72), ('Tempo: 72.5', 72.5), ('tempo = 72', 72), ('速度 80', 80), ('the tempo is 72', 72), ('tempo quarter = 60', 60), ('tempo half = 60', 120), ('tempo eighth = 58', 29),
    ('tempo dotted quarter = 132', 198), ('tempo dotted-quarter note = 40', 60), ('tempo dotted half = 40', 120), ('dotted eighth = 80', 60), ('half = 50', 100), ('half note = 50', 100), ('♩ = 66', 66),
    ('♩. = 40', 60), ('♪=120', 60), ('速度 二分音符 = 60', 120), ('附點四分音符＝40', 60), ('八分音符是 100', 50)])
def test_the_written_forms(said, quarters):
    out = {}; told, bad, rest = tempos.take(said, out)
    assert float(out['settings']['tempo']) == quarters and len(told) == 1 and not bad and not rest.strip() and f'{quarters:g} quarter notes a minute' in told[0]


@pytest.mark.parametrize('said', ['the tempo is wrong', 'tempo 72 from bar 5', 'bar 5 has tempo 72', 'the second half = 60', 'tempo', 'S sings bars 1-2', 'L1: 1=S, 2=A', '速度快一點'])
def test_other_words_are_left_to_the_model(said):
    out = {}; assert tempos.take(said, out) == ([], [], said) and out == {}


@pytest.mark.parametrize('said,why', [
    ('tempo NOTE = 68', 'the note is one of eighth, quarter, dotted quarter, half or dotted half'), ('tempo sixteenth = 68', 'the note is one of'), ('tempo half = 200', 'is 400 quarter notes a minute; 20 to 300'),
    ('tempo 10', 'is 10 quarter notes a minute; 20 to 300'), ('tempo 60\ntempo half = 60', 'do not say the same. Neither is used')])
def test_what_is_not_used_is_told_and_changes_nothing(said, why):
    out = {}; told, bad, rest = tempos.take(said, out); assert not told and len(bad) == 1 and why in bad[0] and out == {} and not rest.strip()


def test_the_bounds_and_the_same_said_twice():
    for n in (20, 300):
        out = {}; assert tempos.take(f'tempo {n}', out)[1] == [] and float(out['settings']['tempo']) == n
    out = {}; assert len(tempos.take('tempo half = 60. tempo 120', out)[0]) == 1 and out['settings']['tempo'] == '120.0'


def test_an_answer_with_nothing_else_does_not_ask_the_model(tmp_path, monkeypatch, capsys):
    got, out, asked = heard(tmp_path, monkeypatch, capsys, 'tempo half = 60')
    assert not asked and got['settings'] == dict(tempo='120.0') and 'the beginning: 60 half notes a minute, which is 120 quarter notes a minute' in out and 'NOT understood' not in out
    assert 'tempo: as printed in the score -> 120.0' in out.split('What this answer changes')[1]


def test_a_note_named_in_other_words_is_not_taken_as_a_quarter(tmp_path, monkeypatch, capsys):
    model = dict(settings=dict(tempo='60'))
    got, out, asked = heard(tmp_path, monkeypatch, capsys, 'please play it at sixty half notes, the speed of the page', model)
    assert asked and not (got.get('settings') or {}).get('tempo') and 'Please write it as "tempo half = 60"' in out
    got, out, asked = heard(tmp_path, monkeypatch, capsys, 'please play it at the speed of sixty quarter notes', model); assert asked and got['settings'] == dict(tempo='60.0')
    (tmp_path / 'answers.json').unlink(); got, out, asked = heard(tmp_path, monkeypatch, capsys, 'the second half is fine, a speed of 60 please', model); assert asked and got['settings'] == dict(tempo='60.0')


def test_what_is_not_used_is_told_with_the_answer(tmp_path, monkeypatch, capsys):
    got, out, asked = heard(tmp_path, monkeypatch, capsys, 'tempo NOTE = 68'); assert not asked and not got.get('settings') and 'NOT understood: NOT APPLIED: "tempo NOTE = 68": the note is one of' in out


@pytest.mark.parametrize('more,listed,first', [((), [1, 2], 68), (('--tempo', '34'), [2], 34)])
def test_the_files_begin_at_the_tempo_that_is_given(tmp_path, monkeypatch, more, listed, first):
    import export
    from test_export_twice import _job
    job = _job(tmp_path / 'p', 0, (4, 4), 4); p = tmp_path / 'p' / 'work' / 'voices.json'; v = json.load(open(p))
    v['systems'][0].setdefault('evidence', {})['tempo'] = [dict(kind='mark', bpm=float(n), printed=n, col=c, unit_unsure=True) for c, n in enumerate((68, 80))]; p.write_text(json.dumps(v))
    monkeypatch.setattr(sys, 'argv', ['export.py', job, '--no-audio', *more]); export.main(); r = json.load(open(tmp_path / 'p' / 'out' / 'export_report.json'))
    assert [x['bar'] for x in r['tempo_unit_unsure']] == listed and r['tempo'] == first
    import mido
    assert [round(mido.tempo2bpm(m.tempo)) for m in mido.MidiFile(tmp_path / 'p' / 'out' / 'midi' / 'all.mid').tracks[0] if m.type == 'set_tempo'] == [first, 80]
