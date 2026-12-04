"""Independent MIDI check: notes in a MIDI file vs a ground-truth MusicXML, via music21 (ties stripped).

usage: midi_vs_truth.py TRUTH.musicxml OUT.mid [--truth-measures 1-4] [--quarter-offset 0]
Compares the multiset of (pitch, onset, duration) in quarters (exact fractions from PPQ) - per part is not
needed for the claim "every chord tone sounds together and every rhythm is right".
"""
import argparse, sys
from collections import Counter
from fractions import Fraction as Fr


def truth_notes(path, mr=None):
    from music21 import converter, stream
    s = converter.parse(path)
    out = Counter()
    for p in s.parts:
        t0 = None
        raw = []
        for m in p.getElementsByClass(stream.Measure):
            if mr and not (mr[0] <= m.number <= mr[1]):
                continue
            if t0 is None:
                t0 = Fr(m.offset).limit_denominator(960)
            for el in m.recurse().notes:
                on = Fr(m.offset + el.getOffsetInHierarchy(m)).limit_denominator(960) - t0
                d = Fr(el.duration.quarterLength).limit_denominator(960)
                for n in (el.notes if el.isChord else [el]):
                    raw.append([n.pitch.midi, on, d, n.tie.type if n.tie else None])
        raw.sort(key=lambda r: r[1])
        merged = []
        for r in raw:            # tie merge (music21 stripTies ignores ties inside Voices)
            if r[3] in ('stop', 'continue'):
                src = next((q for q in merged if q[0] == r[0] and q[1] + q[2] == r[1] and q[3] in ('start', 'continue')), None)
                if src:
                    src[2] += r[2]; src[3] = r[3] if r[3] == 'continue' else 'done'
                    continue
            merged.append(r)
        for pm, on, d, _ in merged:
            out[(pm, on, d)] += 1
    return out


def midi_notes(path, shift=Fr(0)):
    import mido
    mf = mido.MidiFile(path)
    ppq = mf.ticks_per_beat
    out = Counter()
    for tr in mf.tracks:
        now, open_ = 0, {}
        for msg in tr:
            now += msg.time
            if msg.type == 'note_on' and msg.velocity > 0 and msg.channel != 9:
                open_.setdefault((msg.channel, msg.note), []).append(now)
            elif msg.type in ('note_off', 'note_on') and msg.channel != 9:
                st = open_.get((msg.channel, msg.note))
                if st:
                    on = st.pop(0)
                    out[(msg.note, Fr(on, ppq) - shift, Fr(now - on, ppq))] += 1
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('truth'); ap.add_argument('mid')
    ap.add_argument('--truth-measures', default=''); a = ap.parse_args()
    mr = tuple(int(x) for x in a.truth_measures.split('-')) if a.truth_measures else None
    T, M = truth_notes(a.truth, mr), midi_notes(a.mid)
    miss, extra = T - M, M - T
    print(f'truth {sum(T.values())} notes, midi {sum(M.values())} notes, missing {sum(miss.values())}, extra {sum(extra.values())}')
    for k in list(miss)[:8]:
        print('  missing', k)
    for k in list(extra)[:8]:
        print('  extra  ', k)
    sys.exit(0 if not miss and not extra else 1)


if __name__ == '__main__':
    main()
