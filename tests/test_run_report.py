"""run.report: the run report (out/report.md) of a small made-up piece, kept as tests/data/report_expected.md (taken
from run.py before stage 1 (d); python tests/test_run_report.py writes it anew). Every section that has something
to say says it here."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
EXPECTED = os.path.join(HERE, 'data', 'report_expected.md')


def _piece(out):
    work = out / 'work'; work.mkdir(parents=True); (out / 'out').mkdir()
    bars = lambda *st: [dict(status=s, **({'model_says_neither': True} if s == 'model?' else {})) for s in st]
    fused = dict(systems=[dict(page=1, system=0, ncol=3, conflicts=['staff 2 bar 3: the engines read different lengths'],
                               staves=[dict(bars=bars('agree', 'prior', 'model')), dict(bars=bars('agree', 'agree', 'missing')),
                                       dict(bars=bars('agree', 'agree', 'agree'))]),
                          dict(page=2, system=0, ncol=2, conflicts=[],
                               staves=[dict(bars=bars('rule-length', 'single-invalid')), dict(bars=bars('single', 'rule-doubling')),
                                       dict(bars=bars('agree', 'agree'))])],
                 grace_checks=dict(asked=4, seen=3, model='m:2', stopped=True),
                 not_arbitrated=[dict(page=2, system=1, staff=1, bar=4, what='bar', why='no image of the page'),
                                 dict(page=2, system=1, staff=2, bar=5, what='grace note', why='no place on the page')])
    fused['systems'][0]['staves'][0]['bars'][2]['model_says_neither'] = True
    role = lambda r, v: dict(role=r, voices=v)
    voices = dict(voices=['S', 'A'], flags=[dict(page=1, note='two staves without names')],
                  systems=[dict(staves=[role('voice', ['S']), role('voice', ['A']), role('keyboard', [])])] * 2)
    exp = dict(bars=5, bars_played=7, tempo=84, tempo_source='the first tempo mark', tempo_marks=[1], fermatas=1, repeats=[2],
               midi_files=6, audio_files=0, systems_joined_by_hand=[dict(page=2, system=1, of=2)],
               notes_by_hand=[dict(bar=3, page=1, voices=['S'])], opening_tempo_assumed=True, tracks_share_a_channel=True,
               two_notes_in_one_line=[dict(bar=2, page=1, voice='A')], bar_lengths_to_check=[dict(bar=4, page=2, why='3 against 4')])
    json.dump(fused, open(work / 'fused.json', 'w')); json.dump(voices, open(work / 'voices.json', 'w'))
    json.dump(exp, open(out / 'out' / 'export_report.json', 'w'))
    json.dump([dict(page=1, note='which voice is on staff 2?')], open(work / 'questions.json', 'w'))


def report_of(tmp, used_model=True):
    import run
    _piece(tmp)
    run.report(str(tmp), used_model, 'm:1')
    return (tmp / 'out' / 'report.md').read_text()


def test_the_report_is_as_before(tmp_path):
    assert report_of(tmp_path) == open(EXPECTED).read()


def test_the_report_says_when_the_model_was_not_used(tmp_path):
    md = report_of(tmp_path, used_model=False)
    assert 'Local model: not used.' in md and 'local model (not run)' in md


if __name__ == '__main__':
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as d:
        open(EXPECTED, 'w').write(report_of(pathlib.Path(d)))
    print('->', EXPECTED)
