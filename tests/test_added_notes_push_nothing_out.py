"""A note the rule note-between adds never takes the place of a note the voice has without it, whichever way it would (rules:
note-between): random bars of a staff two or three voices share, written with the rule on and off. Every note a voice has in all.mid with
the rule off is there with it on, from its beginning to its end."""
import json, os, random, sys
from fractions import Fraction as F

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import export, playing_order  # noqa: E402

LETTERS = 'CDEFGAB'


def bar(rng, n_layers, L=4):
    """events of a few layers of different rhythm, chords of one to three notes, some tied, some held past the next beginnings, as a
    misread staff has them"""
    out = []
    for layer in range(n_layers):
        t = F(0)
        while t < L:
            d = min(rng.choice([F(1, 2), F(1), F(1), F(2), F(4)]), L - t)
            if rng.random() < .8:
                ps = sorted({(rng.choice(LETTERS), rng.choice([3, 4])) for _ in range(rng.choice([1, 1, 2, 3]))}, key=lambda p: (p[1], LETTERS.index(p[0])))
                out.append(dict(onset=str(t), dur=str(d), rest=False, pitches=[[a, 0, o] for a, o in ps], ties=[rng.random() < .3 for _ in ps], voice=layer + 1))
            t += d
    return sorted(out, key=lambda e: F(e['onset']))


def lines(seed, voices, staff, monkeypatch):
    return leaves(seed, voices, staff, True, monkeypatch, as_tracks=True)


def leaves(seed, voices, staff, on, monkeypatch, as_tracks=False):
    """{voice: every note its lines hold in all.mid}, {voice: the notes of its own file}, as export writes them. Some bars are repeated, in
    some the user says the voices cross"""
    rng = random.Random(seed); n = rng.choice([1, 3, 8])
    bars = [bar(rng, rng.choice([1, 2, 2, 3])) for _ in range(n)]
    status = [rng.choice(['agree', 'prior']) for _ in bars]
    swaps = [dict(col=c, onset='0', voice=rng.choice(['staff:0'] + [f'voice:{v}' for v in staff])) for c in range(n) if rng.random() < .15]
    repeat = [[0, 0] for _ in range(n)]
    if rng.random() < .4:
        repeat[rng.randrange(n)][1] = 2
    st = dict(bars=[dict(events=b, status=x, L='4', a=None, h=None) for b, x in zip(bars, status)])
    fused = dict(systems=[dict(page=1, system=0, ncol=n, lengths=['4'] * n, repeats=repeat, metre_a=[[4, 4]] * n,
                               extents=[[100 * c, 100 * c + 100] for c in range(n)], conflicts=[], staves=[st])])
    vs = dict(voices=voices, systems=[dict(page=1, system=0, evidence={}, staves=[dict(role='voice', voices=staff, swaps=swaps)])])
    monkeypatch.setattr(export.rules, 'SKIP', set() if on else {'note-between'})
    built, per_voice, _, _ = export.build(fused, vs, 96)
    order = playing_order.bar_order(built)
    parts = {v: export.sung(built, order, per_voice[v])[0] for v in per_voice}
    _, voice_of, lines = export.tracks_of(parts, per_voice, built, order, export.sections(voices)[0])
    if as_tracks:
        return [(name, [n[:3] for n in notes]) for name, notes in lines]
    out = {}
    for name, notes in lines:
        assert not export.overlaps(notes), (seed, name, 'a track of all.mid holds two notes at once')
        out.setdefault(voice_of.get(name, name), []).extend(notes)
    return out, parts


def held(note, notes):
    return any(p == note[2] and s <= note[0] and s + d >= note[0] + note[1] for s, d, p in (x[:3] for x in notes))


@pytest.mark.parametrize('where', ['all.mid', 'own file'])
@pytest.mark.parametrize('voices, staff', [(['S', 'A'], ['S', 'A']), (['S', 'A', 'T'], ['S', 'A', 'T']), (['S1', 'S2', 'A'], ['S1', 'S2', 'A']),
                                           (['S', 'S1', 'S2', 'A'], ['S', 'A']), (['S', 'S1', 'S2', 'A'], ['S1', 'A'])])
def test_every_note_a_voice_has_without_the_rule_is_there_with_it(where, voices, staff, monkeypatch):
    lost = []; added = 0; k = ('all.mid', 'own file').index(where)
    for seed in range(300):
        off, on = leaves(seed, voices, staff, False, monkeypatch)[k], leaves(seed, voices, staff, True, monkeypatch)[k]
        lost += [(seed, v, n[:3]) for v in off for n in off[v] if not held(n, on.get(v, []))]
        added += sum(not held(n, off.get(v, [])) for v in on for n in on[v])
    assert added > 100            # the rule has something to do in them
    assert not lost, (len(lost), len({x[0] for x in lost}), lost[:6])


@pytest.mark.parametrize('voices, staff', [(['S', 'A'], ['S', 'A']), (['S', 'A', 'T'], ['S', 'A', 'T']), (['S', 'S1', 'S2', 'A'], ['S', 'A'])])
def test_a_note_two_voices_have_changes_nothing_in_all_mid(voices, staff, monkeypatch):
    """with these notes given to both and with none of them given: the same tracks of all.mid, note for note"""
    real = export.between; given = stem = 0
    for seed in range(300):
        got = {}
        for k, fn in dict(all=real, told=lambda stack, k: [x for x in real(stack, k) if x[2]], none=lambda stack, k: []).items():
            monkeypatch.setattr(export, 'between', fn)
            got[k] = (lines(seed, voices, staff, monkeypatch), leaves(seed, voices, staff, True, monkeypatch)[1])
        assert got['all'][0] == got['told'][0], seed
        given += got['all'][1] != got['told'][1]; stem += got['told'][0] != got['none'][0]
    assert given > 10 and stem > 10             # the files of the voices do have them, and the lines have those told by their stem


def test_an_added_note_tied_on_does_not_break_off_an_own_note_of_its_pitch():
    """flatten joins by pitch alone. The voice's own note is held from bar 1 into bar 2; one it has besides, of that pitch, begins in between"""
    ev = lambda on, d, p, tie, added=(): dict(onset=F(on), dur=F(d), fermata=False, notes=[(p, tie)], added=list(added))
    bars = [dict(L=F(4)), dict(L=F(4))]
    own = [[ev(0, 4, 69, True)], [ev(0, 4, 69, False)]]
    with_ = [[*own[0], ev(1, 1, 69, False, [69])], own[1]]
    assert export.flatten(bars, [0, 1], own)[0] == [(0, 8, 69)]
    assert export.flatten(bars, [0, 1], with_)[0] != [(0, 8, 69)]                                   # the defect: it is in pieces
    assert export.sung(bars, [0, 1], with_)[0] == [(0, 8, 69)]                                      # whole, and no piece of it struck again
    assert export.sung(bars, [0, 1], with_)[1:] == export.flatten(bars, [0, 1], own)[1:]
    # the other way round: the added note is the one held, an own one begins in between
    turned = [[ev(0, 4, 69, True, [69]), ev(1, 1, 69, False)], [ev(0, 4, 69, False, [69])]]
    assert (0, 8, 69) in export.sung(bars, [0, 1], turned)[0] and any(n[:2] == (1, 1) for n in export.sung(bars, [0, 1], turned)[0])
    # a tie from an added note into an own one still joins them: the note is longer, none is cut
    into = [[ev(0, 4, 69, True, [69])], [ev(0, 4, 69, False)]]
    assert export.sung(bars, [0, 1], into)[0] == [(0, 8, 69)]


@pytest.mark.parametrize('share', [.2, .5])
def test_whatever_is_added_every_own_note_is_held_whole_and_no_added_one_is_gone(share):
    """no matter how the added notes came to the voice: random notes, any of them added, few pitches so that they meet"""
    for seed in range(400):
        rng = random.Random(seed); bars = [dict(L=F(4))] * rng.choice([1, 2, 4]); order = list(range(len(bars))) * rng.choice([1, 2]); events = []
        for _ in bars:
            b = []
            for _ in range(rng.randrange(1, 9)):
                on = F(rng.randrange(8), 2); ps = rng.sample(range(60, 64), rng.choice([1, 1, 2]))
                b.append(dict(onset=on, dur=min(rng.choice([F(1, 2), F(1), F(2), F(4)]), 4 - on), fermata=False, notes=[(p, rng.random() < .4) for p in ps],
                              added=[p for p in ps if rng.random() < share]))
            events.append(b)
        alone = lambda own: export.flatten(bars, order, [[dict(e, notes=[n for n in e['notes'] if (n[0] not in e['added']) == own]) for e in b] for b in events])[0]
        got = export.sung(bars, order, events)[0]
        assert all(held(n, got) for n in alone(True)), (seed, 'own')
        assert all(held(n, got) for n in alone(False)), (seed, 'added')
        every = {(n[0], n[2]) for own in (True, False) for n in alone(own)}
        assert {(n[0], n[2]) for n in got} <= every, seed                 # nothing begins where no note does
