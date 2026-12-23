"""Sentences about the playing order and bars of rest in the user's own words (answer.in_forms): the model only rewrites them in
the forms the user could have written; what it writes is read and checked like those, and what is not used stays open."""
import json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
sys.path.insert(0, os.path.dirname(__file__))
import answer, playing_order as P  # noqa: E402

SYSTEMS = [dict(page=1, system=0, ncol=20), dict(page=2, system=0, ncol=20)]
TIMES = dict(kind='playing order', note='The repeat of bars 13-20 is played twice. If 3 times is meant for it, answer "repeat 13-20 x3". ' + P.COUNTED)


def forms(said, *form, qs=(), parts=None, out=None):
    out = {} if out is None else out; seen = []
    def ask(prompt, schema):
        seen.append(prompt)
        return dict(forms=[dict(part=i, form=f) for i, f in enumerate(form, 1)])
    told, left = answer.in_forms(parts or [said], said, list(qs), SYSTEMS, out, ask)
    return out, told, left, seen[0]


def test_a_sentence_put_in_a_form_is_taken_like_the_form_and_shown_with_the_words_it_came_from():
    out, told, left, prompt = forms('bars 5 to 8 three times please', 'repeat 5-8 x3')
    assert out['order']['times'] == [{'from': 'p1.s0.b4', 'to': 'p1.s0.b7', 'times': 3}] and left == []
    assert told == ['"bars 5 to 8 three times please" -> bars 5-8 are played 3 times in all'] and '1. bars 5 to 8 three times please' in prompt
    assert forms('開頭空十一小節，在第一小節前', 'before bar 1 rest 11 bars')[0]['rests'] == {'p1.s0.b0': {'before': 11}}


def test_a_number_may_come_from_the_question_but_not_from_nowhere():
    out, _, left, prompt = forms('three times', 'repeat 13-20 x3', qs=[TIMES])
    assert out['order']['times'][0]['to'] == 'p1.s0.b19' and left == [] and 'answer "repeat 13-20 x3"' in prompt
    assert forms('three times', 'repeat 13-20 x3')[0::2][:2] == ({}, ['three times'])            # no question names them
    assert forms('back to the sign, then to the Fine', 'after bar 30 go back to bar 4, stop at bar 12')[0] == {}
    assert forms('eleven bars before we come in', 'before bar 1 rest 12 bars', qs=[TIMES])[0] == {}
    # the example of how a bar can be named, in every question, is no number the question names
    assert forms('three times', 'repeat 2-3 x3', qs=[TIMES])[0] == {}
    assert forms('three times', 'repeat 1-1 x3', qs=[TIMES])[0] == {} and forms('bar 1 three times', 'repeat 1-1 x3')[0]


@pytest.mark.parametrize('form', ['', 'play it three times', 'repeat 5-8 x3 and softly', 'repeat 8-5 x3', 'repeat 5-8 x3, after bar 8 no jump'])
def test_what_is_not_wholly_a_form_changes_nothing_and_stays_open(form):
    out, told, left, _ = forms('5 8', form, out=dict(tempo=1))
    assert out == dict(tempo=1) and told == [] and left == ['5 8']


def test_a_part_with_one_half_that_cannot_be_placed_is_not_taken_by_halves():
    for form in ('before bar 99 rest 8 bars, repeat 5-8 x3', 'before bar 11 rest 8 bars, repeat 5-99 x3'):
        out, told, left, _ = forms('5 8 11 99', form)
        assert out == {} and told == [] and left == ['5 8 11 99'], form


def test_every_part_stands_for_itself():
    out, told, left, _ = forms('5 8 11 and x', 'repeat 5-8 x3', '', 'before bar 11 rest 8 bars', parts=['a', 'b', 'c'])
    assert left == ['b'] and out['order']['times'] and out['rests'] and len(told) == 2
    assert answer.in_forms(['a'], 'a', [], SYSTEMS, {}, lambda *_: dict(forms=[]))[1] == ['a']      # the model left it out


def test_number_words():
    assert answer.number_words('bar 72, twelve, 第十一小節, 二十, 三十二, 一百二十, 兩次') == {72, 12, 11, 20, 32, 120, 2}


def test_the_answer_step_asks_again_only_about_what_was_unclear(tmp_path, monkeypatch, capsys):
    calls = []
    def run(said, *replies):
        (tmp_path / 'work').mkdir(exist_ok=True); left = list(replies)
        for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', dict(systems=[dict(s, staves=[]) for s in SYSTEMS])),
                        ('work/voices.json', dict(voices=[], systems=[])), ('work/staves.json', {}), ('work/questions.json', [dict(TIMES, page=1)])):
            json.dump(d, open(tmp_path / name, 'w'))
        monkeypatch.setattr(answer.guide, 'ask', lambda *a: (calls.append(a[2]), left.pop(0))[1])
        monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), said]); calls.clear(); answer.main()
        return json.load(open(tmp_path / 'answers.json')), capsys.readouterr().out
    first = dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=True, unclear=['the last part three times'])
    a, out = run('the last part three times', first, dict(forms=[dict(part=1, form='')]))
    assert 'NOT understood: the last part three times' in out and not a.get('order') and not a['confirmed'] and len(calls) == 2
    a, out = run('the last part three times', first, dict(forms=[dict(part=1, form='repeat 13-20 x3')]))
    assert '"the last part three times" -> bars 13-20 are played 3 times' in out and 'NOT understood' not in out
    assert a['order']['times'][0]['times'] == 3 and not a['confirmed'] and a['unclear'] == []
    # the numbers of the whole answer count, not only those of the part
    a, out = run('bars 5 to 8 three times', dict(first, unclear=['three times']), dict(forms=[dict(part=1, form='repeat 5-8 x3')]))
    assert a['order']['times'][-1]['from'] == 'p1.s0.b4' and 'The whole answer: "bars 5 to 8 three times"' in calls[1]
    run('yes', dict(first, unclear=[])); assert len(calls) == 1
