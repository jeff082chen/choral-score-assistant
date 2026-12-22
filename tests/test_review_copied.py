"""review.py: a bar the sign 'repeat the bar before' filled is as unsure as the bar it plays. Where that bar is
listed, the copy is listed too (reason copied), saying which bar it plays; its content is unchanged."""
import json, os, subprocess, sys
import numpy as np
from PIL import Image
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')

E = dict(onset='0', dur='1', pitches=[['E', 0, 4]], ties=[False], rest=False)


def bar(status, events=(E,), sign=False):
    b = dict(L='1', status=status, source='homr', events=[dict(e) for e in events], h=[dict(e) for e in events])
    if sign:
        b.update(again=True, sign=True)
    return b


def job(tmp, first_status, more=()):
    """one system of one staff: a bar, then two bars of the sign that play it; more systems after it"""
    w = tmp / 'work'
    (w / 'pages').mkdir(parents=True)
    Image.fromarray(np.full((400, 1200), 255, np.uint8)).save(w / 'pages' / 'p-001.png')
    st = lambda bars: dict(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=bars)
    systems = [dict(page=1, system=0, ncol=3, extents=[[100, 400], [400, 700], [700, 1000]],
                    staves=[st([bar(first_status), bar('repeat-sign', sign=True), bar('repeat-sign', sign=True)])])]
    for i, bars in enumerate(more):
        systems.append(dict(page=1, system=i + 1, ncol=len(bars), extents=[[100 + 300 * c, 400 + 300 * c] for c in range(len(bars))],
                            staves=[st(bars)]))
    for s in systems:
        s.update(lengths=[b['L'] for b in s['staves'][0]['bars']], repeats=[[0, 0]] * s['ncol'])
    json.dump(dict(systems=systems), open(w / 'fused.json', 'w'))
    json.dump(dict(voices=['S'], systems=[dict(evidence={}, staves=[dict(role='voice', voices=['S'])]) for _ in systems]), open(w / 'voices.json', 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True)
    return json.load(open(tmp / 'out' / 'review' / 'review.json'))['items']


def test_the_copies_of_a_listed_bar_are_listed_and_say_which_bar_they_play(tmp_path):
    items = job(tmp_path, 'single-invalid')
    assert [(i['bar'], i['reason']) for i in items] == [(1, 'single-invalid'), (2, 'copied'), (3, 'copied')]
    assert all(i['copied_from'] == dict(bar=1, reason='single-invalid') and '(bar 1, listed as single-invalid)' in i['why']
               for i in items[1:])
    assert items[1]['kept'] == items[0]['kept']                 # the content is as it was


def test_the_copies_of_a_settled_bar_are_not_listed(tmp_path):
    assert job(tmp_path, 'agree') == []


def test_a_copy_over_a_line_break_goes_back_to_the_bar_it_plays(tmp_path):
    items = job(tmp_path, 'prior', more=[[bar('repeat-sign', sign=True)]])
    assert [(i['bar'], i['reason']) for i in items][-1] == (4, 'copied') and items[-1]['copied_from']['bar'] == 1


def test_a_bar_after_a_listed_bar_that_holds_no_sign_is_not_listed(tmp_path):
    items = job(tmp_path, 'single-invalid', more=[[bar('agree')]])
    assert [(i['bar'], i['reason']) for i in items] == [(1, 'single-invalid'), (2, 'copied'), (3, 'copied')]
