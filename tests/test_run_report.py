"""run.report: the run report (out/report.md) of a small made-up piece, kept as tests/data/report_expected.md (taken
from run.py before stage 1 (d); python tests/test_run_report.py writes it anew). Every section that has something
to say says it here."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
EXPECTED = os.path.join(HERE, 'data', 'report_expected.md')


def _piece(out):
    work = out / 'work'; work.mkdir(parents=True); (out / 'out').mkdir()
    bars = lambda *st: [dict(status=s) for s in st]
    fused = dict(systems=[dict(page=1, system=0, ncol=3, conflicts=['staff 2 bar 3: the engines read different lengths'],
                               staves=[dict(bars=bars('agree', 'prior', 'prior')), dict(bars=bars('agree', 'agree', 'missing')),
                                       dict(bars=bars('agree', 'agree', 'agree'))]),
                          dict(page=2, system=0, ncol=2, conflicts=[],
                               staves=[dict(bars=bars('rule-length', 'single-invalid')), dict(bars=bars('single', 'rule-doubling')),
                                       dict(bars=bars('agree', 'agree'))])],
                 grace_checks=dict(asked=4, seen=3, model='m:2', without='unreachable', reused=1, unconfirmed=[]),
                 not_arbitrated=[dict(page=2, system=1, staff=2, bar=5, what='grace note', why='no place on the page')])
    role = lambda r, v: dict(role=r, voices=v)
    voices = dict(voices=['S', 'A'], flags=[dict(page=1, note='two staves without names')],
                  systems=[dict(staves=[role('voice', ['S']), role('voice', ['A']), role('keyboard', [])])] * 2)
    exp = dict(bars=5, bars_played=7, tempo=84, tempo_source='the first tempo mark', tempo_marks=[1], fermatas=1, repeats=[2],
               midi_files=6, audio_files=0, audio=dict(asked=True, made=0, of=6, lacks=['fluidsynth'], failed=[]), systems_joined_by_hand=[dict(page=2, system=1, of=2)],
               notes_by_hand=[dict(bar=3, page=1, voices=['S'])], notes_by_hand_of_all=[dict(bar=3, page=1, beat=2, voices=['S', 'A'])], opening_tempo_assumed=True, tracks_share_a_channel=True,
               grace_notes_unconfirmed=dict(why='unreachable', places=[dict(page=1, system=1, staff=1, bar=2, stands=False), dict(page=2, system=1, staff=2, bar=4, stands=True)]),
               two_notes_in_one_line=[dict(bar=2, page=1, voice='A')], bar_lengths_to_check=[dict(bar=4, page=2, why='3 against 4')])
    json.dump(fused, open(work / 'fused.json', 'w')); json.dump(voices, open(work / 'voices.json', 'w'))
    json.dump(exp, open(out / 'out' / 'export_report.json', 'w'))
    json.dump([dict(page=1, note='which voice is on staff 2?')], open(work / 'questions.json', 'w'))


def report_of(tmp):
    import run
    _piece(tmp)
    run.report(str(tmp))
    return (tmp / 'out' / 'report.md').read_text()


def test_the_report_is_as_before(tmp_path):
    assert report_of(tmp_path) == open(EXPECTED).read()



def test_the_report_says_how_to_answer_about_the_bars_of_a_system_and_what_was_answered(tmp_path):
    import run
    _piece(tmp_path); f = tmp_path / 'work' / 'fused.json'; d = json.load(open(f)); d['systems'][1]['conflicts'] = ['bar count: audiveris 2, homr 3, image 3 -> kept 2', 'key: x']; json.dump(d, open(f, 'w')); run.report(str(tmp_path))
    md = (tmp_path / 'out' / 'report.md').read_text(); assert '-> kept 2. Where the page shows another number of bars, say it: "page 2 system 1 has N bars"\n- page 2 system 1: key: x\n' in md and 'number of bars you gave' not in md
    (tmp_path / 'answers.json').write_text(json.dumps(dict(counts={'p2.s0': 2}))); run.report(str(tmp_path))
    assert '## Systems whose number of bars you gave\n\n- page 2 system 1: 2 bars. The length of bar 4 is not sure' in (tmp_path / 'out' / 'report.md').read_text()


def test_the_fermatas_stand_in_a_section_of_their_own(tmp_path):
    """the lines without a heading before it (the opening tempo, the channels) are not under it"""
    import run
    _piece(tmp_path); f = tmp_path / 'work' / 'fused.json'; d = json.load(open(f)); d['systems'][0]['staves'][0]['bars'][1]['events'] = [dict(onset='0', dur='4', rest=False, pitches=[['C', 0, 4]], ties=[False], fermata=True)]
    json.dump(d, open(f, 'w')); run.report(str(tmp_path)); md = (tmp_path / 'out' / 'report.md').read_text()
    here = md.split('\n## Fermatas\n')[1].split('\n## ')[0]; assert '- bar 2 (page 1): beat 1 on staff 1 (S)' in here and 'Opening tempo' not in here and 'MIDI channel' not in here


if __name__ == '__main__':
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as d:
        open(EXPECTED, 'w').write(report_of(pathlib.Path(d)))
    print('->', EXPECTED)
