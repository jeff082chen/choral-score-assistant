"""3.0 rules taken from MuseScore Studio's engraving code (references/musescore-research.md). Each test names the
rule id of the research file; the fixture is the smallest notation case the rule decides. Fail-first: on 2.3.0
the grace / unison / melisma / head-column cases give the wrong pitch, alignment or no flag
(tests/baseline_2.3.0/v30_musescore_failfirst.txt)."""
import os, sys
from fractions import Fraction as Fr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_p0 import ev, score   # noqa: E402
import music, score as S, validate as V   # noqa: E402


def spell(items, key=0):
    return [a for a, _ in music.spell(items, lambda n: key)]


def it(m, on, step, octave, printed=None, tie_from=None, event=None, grace=0):
    return dict(measure=m, onset=Fr(on), step=step, octave=octave, printed=printed, tie_from=tie_from, event=event,
                grace=grace)


# ----------------------------------------------------------------------------- ACC: accidental state
def test_acc1_state_is_per_line_and_octave_and_cancelled_by_the_barline():
    # AccidentalState is indexed by absStep (letter + octave): F#4 does not alter F5; the next bar starts again
    got = spell([it(0, 0, 'F', 4, 1), it(0, 1, 'F', 5), it(0, 2, 'F', 4), it(1, 0, 'F', 4)])
    assert got == [1, 0, 1, 0]


def test_acc2_grace_accidental_holds_for_the_main_note():
    # Chord::cmdUpdateNotes updates grace notes before the chord: grace F#4, then main F4 printed without a sign
    got = spell([it(0, 0, 'F', 4, None, event='main'), it(0, 0, 'F', 4, 1, event='g', grace=1)])
    assert got == [1, 1]


def test_acc3_unison_accidental_is_shared_by_the_voices():
    # voice 1 F#4 with a sharp, voice 2 F4 (no sign of its own, shared notehead) at the same onset -> F#4
    got = spell([it(0, 0, 'F', 4, 1, event='v1'), it(0, 0, 'F', 4, None, event='v2')])
    assert got == [1, 1]
    # different signs printed at one onset (altered unison): each note keeps its own
    got = spell([it(0, 0, 'F', 4, 1, event='v1'), it(0, 0, 'F', 4, 0, event='v2')])
    assert got == [1, 0]


def test_acc4_tied_note_keeps_its_pitch_but_a_reattack_follows_the_key():
    # Note::updateAccidental: a tied-back note with the same tpc shows no sign; MuseScore restates the
    # accidental on the next note of that line (tieContext), so an unmarked re-attack is the key's pitch
    got = spell([it(0, 3, 'F', 4, 1), it(1, 0, 'F', 4, None, tie_from=1), it(1, 1, 'F', 4)])
    assert got == [1, 1, 0]


def test_acc_respell_uses_grace_order_and_shared_unisons():
    evs = [ev('P1', 0, '1', 0, 1, ['F4']), ev('P1', 0, '2', 0, 1, ['F4'])]
    evs[0]['notes'][0]['printed'] = 1
    g = ev('P1', 0, '1', 1, 0, ['C5'])
    g['grace'] = True
    g['id'] += '.g0'
    g['notes'][0]['printed'] = 1
    main = ev('P1', 0, '1', 1, 1, ['C5'])
    sc = score(evs + [g, main], n=1)
    S.respell(sc)
    alters = {e['id']: e['notes'][0]['alter'] for e in sc['events']}
    assert alters[evs[1]['id']] == 1 and alters[main['id']] == 1


# ----------------------------------------------------------------------------- CHD: chord noteheads
def test_chd1_mirroring_walks_from_the_far_end_of_the_stem():
    # layoutChords2: a second switches side, the next non-second returns to the normal side
    assert music.mirrored_heads([0, 1], True) == [False, True]          # up-stem: upper head right
    assert music.mirrored_heads([0, 1], False) == [True, False]         # down-stem: lower head left
    assert music.mirrored_heads([0, 1, 2], True) == [False, True, False]
    assert music.mirrored_heads([0, 1, 3, 4], True) == [False, True, False, True]
    assert music.mirrored_heads([4, 4], True) == [False, True]          # altered unison counts as a conflict


def _chord(xs, pitches):
    e = ev('P1', 0, '1', 0, 4, pitches)
    for n, x in zip(e['notes'], xs):
        n['src'] = dict(page=1, bbox=[x, 100, 12, 10])
    return e


def test_chd1_head_columns_flag_a_misread_step():
    ok = score([_chord([100, 112], ['C4', 'D4'])], n=1)                 # second, heads in two columns
    assert not any(d['code'] == 'R_HEAD_COLUMNS' for d in V.validate(ok))
    bad = score([_chord([100, 100], ['C4', 'D4'])], n=1)                # 'second' printed in one column: misread
    assert any(d['code'] == 'R_HEAD_COLUMNS' for d in V.validate(bad))
    bad2 = score([_chord([100, 112], ['C4', 'E4'])], n=1)               # displaced heads without a second
    assert any(d['code'] == 'R_HEAD_COLUMNS' for d in V.validate(bad2))


# ----------------------------------------------------------------------------- LYR: lyrics alignment
def test_lyr1_melisma_syllable_is_left_aligned_to_its_note():
    import lyrics as L
    s = 10
    notes = [dict(x=100, id='a'), dict(x=130, id='b'), dict(x=160, id='c'), dict(x=190, id='d')]
    # "Glo-" starts a two-note melisma: MuseScore left-aligns it with head a; its centre lies near head b
    syls = [dict(x0=94, x1=150, x=122, text='Glo'), dict(x0=152, x1=168, x=160, text='ri'),
            dict(x0=182, x1=198, x=190, text='a')]
    L.align(syls, notes, s)
    assert [(y['note'], y['anchor']) for y in syls] == [('a', 'left'), ('c', 'center'), ('d', 'center')]


def test_lyr1_left_anchor_cannot_excuse_an_ordinary_syllable():
    import lyrics as L
    s = 10
    notes = [dict(x=100, id='a'), dict(x=130, id='b'), dict(x=160, id='c')]
    syls = [dict(x0=90, x1=110, x=100, text='one'), dict(x0=120, x1=140, x=130, text='two'),
            dict(x0=150, x1=170, x=160, text='three')]
    L.align(syls, notes, s)
    assert [(y['note'], y['anchor']) for y in syls] == [('a', 'center'), ('b', 'center'), ('c', 'center')]
