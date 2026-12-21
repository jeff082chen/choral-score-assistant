"""Audio asked for and not made is said, never skipped in silence (export.py): which program or sound font it lacks,
or which files failed and how; the MIDI and MusicXML are still written and the exit code is NO_AUDIO. Audio not asked
for (--no-audio) is no fault. fluidsynth and ffmpeg are faked on a PATH of their own."""
import json, os, stat, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
sys.path.insert(0, HERE)
from test_export_twice import _job  # noqa: E402


def fake(bin_dir, name, body):
    """a program written in this Python; body sees its arguments as a"""
    p = bin_dir / name
    p.write_text(f"#!{sys.executable}\nimport sys\na = sys.argv[1:]\n{body}\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


WRITES_WAV = "open(a[a.index('-F') + 1], 'wb').write(b'RIFF')"
WRITES_MP3 = "open(a[-1], 'wb').write(b'ID3')"


@pytest.fixture
def piece(tmp_path, monkeypatch):
    """a piece of two bars, a PATH holding only the programs a test fakes, a sound font that is there"""
    import export
    b = tmp_path / 'bin'
    b.mkdir()
    monkeypatch.setenv('PATH', str(b))
    sf = tmp_path / 'bank.sf2'
    sf.write_bytes(b'sfbk')
    monkeypatch.setattr(export, 'find_soundfont', lambda given=None: str(sf))
    return b, _job(tmp_path / 'p', 0, (4, 4), 4), tmp_path / 'p' / 'out'


def export_it(job, monkeypatch, *more):
    import export
    monkeypatch.setattr('sys.argv', ['export.py', job, '--tempo', '96'] + list(more))
    try:
        export.main()
        code = 0
    except SystemExit as e:
        code = e.code
    return code


def test_audio_asked_for_without_fluidsynth_and_ffmpeg_is_said_and_the_rest_is_written(piece, monkeypatch, capsys):
    import export
    _, job, out = piece
    assert export_it(job, monkeypatch) == export.NO_AUDIO
    au = json.load(open(out / 'export_report.json'))['audio']
    assert au == dict(asked=True, made=0, of=au['of'], lacks=['fluidsynth', 'ffmpeg'], failed=[]) and au['of'] > 0
    assert 'AUDIO NOT MADE: not made: fluidsynth, ffmpeg not found' in capsys.readouterr().err
    assert (out / 'midi' / 'all.mid').exists() and (out / 'score.musicxml').exists()


def test_no_audio_asked_for_is_no_fault(piece, monkeypatch, capsys):
    import export
    _, job, out = piece
    assert not export_it(job, monkeypatch, '--no-audio')
    au = json.load(open(out / 'export_report.json'))['audio']
    assert au == dict(asked=False, made=0, of=0, lacks=[], failed=[]) and 'AUDIO NOT MADE' not in capsys.readouterr().err
    assert export.audio_said(au) == 'not asked for (--no-audio)'


def test_a_missing_sound_font_is_said(piece, monkeypatch):
    import export
    b, job, out = piece
    fake(b, 'fluidsynth', WRITES_WAV); fake(b, 'ffmpeg', WRITES_MP3)
    monkeypatch.setattr(export, 'find_soundfont', lambda given=None: None)
    assert export_it(job, monkeypatch) == export.NO_AUDIO
    assert json.load(open(out / 'export_report.json'))['audio']['lacks'] == ['a sound font']


def test_a_failing_program_is_said_with_its_code_and_last_line(piece, monkeypatch):
    import export
    b, job, out = piece
    fake(b, 'fluidsynth', "sys.stderr.write('fluidsynth: error: bad bank\\n'); sys.exit(2)"); fake(b, 'ffmpeg', WRITES_MP3)
    assert export_it(job, monkeypatch) == export.NO_AUDIO
    au = json.load(open(out / 'export_report.json'))['audio']
    assert au['made'] == 0 and len(au['failed']) == au['of']
    assert au['failed'][0]['why'] == 'fluidsynth failed (2): fluidsynth: error: bad bank'
    fake(b, 'fluidsynth', WRITES_WAV); fake(b, 'ffmpeg', "sys.stderr.write('Unknown encoder libmp3lame\\n'); sys.exit(1)")
    assert export_it(job, monkeypatch) == export.NO_AUDIO
    assert json.load(open(out / 'export_report.json'))['audio']['failed'][0]['why'] == 'ffmpeg failed (1): Unknown encoder libmp3lame'


def test_audio_made_is_no_fault(piece, monkeypatch, capsys):
    import export
    b, job, out = piece
    fake(b, 'fluidsynth', WRITES_WAV); fake(b, 'ffmpeg', WRITES_MP3)
    assert not export_it(job, monkeypatch)
    au = json.load(open(out / 'export_report.json'))['audio']
    assert au['made'] == au['of'] > 0 and not au['lacks'] and not au['failed'] and (out / 'audio' / 'all.mp3').exists()
    assert export.audio_said(au) == f'{au["of"]} of {au["of"]} made' and 'AUDIO NOT MADE' not in capsys.readouterr().err
