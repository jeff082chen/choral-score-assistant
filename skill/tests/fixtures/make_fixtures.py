"""Generate the synthetic ground-truth fixtures (MusicXML) and, when MuseScore is installed, engraved PDFs.

usage: python3 tests/fixtures/make_fixtures.py OUTDIR
Each fixture is small and targets one failure class of v1:
  chords.musicxml   4-6 note chords, staggered/interleaved accidentals, displaced seconds, accidental carry
                    within the bar, tie into the next bar followed by a re-attack of the same letter
  voices.musicxml   two voices on one staff (8ths over whole/half notes), the v1 MIDI-serialization case
  rhythm.musicxml   6/8, triplets, dotted rhythms, 16ths, rests inside bars, a chord tie on only one chord note
  satb.musicxml     4 choir staves (tenor treble8) + piano grand staff, ties across barlines, a pickup bar
The PDF engraving comes from MuseScore 3 - the CV detector is evaluated against the music21 truth, so the same
engraver never grades itself (truth is the MusicXML we wrote, not MuseScore's reading of it).
"""
import os, subprocess, sys
from music21 import stream, note, chord, meter, key, clef, duration, tie, tempo, metadata, instrument


def ch(pitches, ql=1.0, ties=None):
    c = chord.Chord(pitches, quarterLength=ql)
    if ties:
        for n, t in zip(c.notes, ties):
            if t:
                n.tie = tie.Tie(t)
    return c


def n_(p, ql=1.0, t=None):
    x = note.Note(p, quarterLength=ql)
    if t:
        x.tie = tie.Tie(t)
    return x


def part(name, measures, cl=None, ks=0, ts='4/4', inst=None):
    p = stream.Part()
    p.partName = name
    if inst:
        p.insert(0, inst)
    for i, content in enumerate(measures):
        m = stream.Measure(number=i + 1)
        if i == 0:
            m.append(cl or clef.TrebleClef())
            m.append(key.KeySignature(ks))
            m.append(meter.TimeSignature(ts))
        if isinstance(content, tuple):          # (voice1 list, voice2 list)
            for vi, items in enumerate(content):
                v = stream.Voice(id=str(vi + 1))
                for it in items:
                    v.append(it)
                m.insert(0, v)
        else:
            for it in content:
                m.append(it)
        p.append(m)
    return p


def chords():
    s = stream.Score(); s.metadata = metadata.Metadata(title='chords')
    s.append(part('Piano', [
        [ch(['C#4', 'E-4', 'G4', 'B-4']), ch(['D4', 'F#4', 'A4', 'C#5']), ch(['E4', 'F4', 'G#4', 'B4']), ch(['D-4', 'F4', 'A-4', 'C-5'])],
        [ch(['C4', 'E4', 'G#4', 'B4', 'D#5'], 2), ch(['E-4', 'G-4', 'B-4', 'D-5', 'F5', 'A-5'], 2)],
        [n_('F#4'), n_('F4'), ch(['F4', 'A4']), n_('F#4')],
        [ch(['C#5', 'E5']), ch(['G#4', 'B4'], 3, ['start', None])],
        [ch(['G#4', 'B4'], 1, ['stop', None]), n_('G4'), ch(['A#3', 'C#4', 'E4', 'F#4']), ch(['B-3', 'D4', 'E-4', 'G4'])],
    ]))
    s.append(part('Piano L', [
        [ch(['C#3', 'E3', 'G#3', 'B3'], 2), ch(['D-2', 'A-2', 'F3'], 2)],
        [ch(['F#2', 'C#3', 'A#3'], 4)],
        [ch(['G2', 'B-2', 'D3', 'F#3']), ch(['A2', 'C3', 'E-3', 'G3']), ch(['B2', 'D#3', 'F#3', 'A3']), ch(['C3', 'E3', 'G3', 'B-3'])],
        [n_('E2', 4)],
        [ch(['E2', 'B2'], 4)],
    ], clef.BassClef()))
    return s


def voices():
    s = stream.Score(); s.metadata = metadata.Metadata(title='voices')
    e = lambda p: n_(p, 0.5)
    s.append(part('Bass', [
        ([e('E3'), e('E3'), e('A2'), e('D3'), e('E3'), e('E3'), n_('E3', 0.75), n_('C3', 0.25)], [n_('A2', 4)]),
        ([n_('C3', 0.25), n_('D3', 0.75, 'start'), n_('D3', 3, 'stop')], [n_('G2', 4)]),
        ([e('D3'), e('D3'), e('C3'), e('D3'), n_('C3', 1), n_('D3', 1)], [n_('G2', 2), n_('F#2', 1), n_('F2', 1)]),
        [n_('E2', 4)],
    ], clef.BassClef(), ts='4/4'))
    return s


def rhythm():
    s = stream.Score(); s.metadata = metadata.Metadata(title='rhythm')
    p = stream.Part(); p.partName = 'Soprano'
    m1 = stream.Measure(number=1); m1.append([clef.TrebleClef(), key.KeySignature(-2), meter.TimeSignature('6/8')])
    m1.append([n_('B-4', 1.5), n_('C5', 0.5), n_('D5', 0.5), n_('E-5', 0.5)])
    m2 = stream.Measure(number=2); m2.append([n_('F5', 0.75), n_('E-5', 0.25), n_('D5', 0.5), note.Rest(quarterLength=0.5), n_('C5', 1.0)])
    m3 = stream.Measure(number=3); m3.append(meter.TimeSignature('4/4'))
    trip = [n_('B-4', 1 / 3), n_('C5', 1 / 3), n_('D5', 1 / 3)]
    for t in trip:
        t.duration = duration.Duration(quarterLength=1 / 3)
    m3.append(trip + [n_('E-5', 0.25), n_('F5', 0.25), n_('G5', 0.5), note.Rest(quarterLength=1), ch(['B-4', 'D5'], 1, ['start', None])])
    m4 = stream.Measure(number=4); m4.append([ch(['B-4', 'F5'], 2, ['stop', None]), n_('A4', 1.5), n_('B-4', 0.5)])
    p.append([m1, m2, m3, m4])
    s.append(p)
    return s


def satb():
    s = stream.Score(); s.metadata = metadata.Metadata(title='satb')
    s.insert(0, tempo.MetronomeMark(number=72))
    pick = lambda items: items
    S = part('Soprano', [[n_('D5')], [n_('G5', 2), n_('F#5'), n_('E5')], [n_('D5', 4, 'start')], [n_('D5', 1, 'stop'), n_('C5'), n_('B4', 2)]],
             ts='4/4')
    A = part('Alto', [[n_('B4')], [n_('B4', 2), n_('A4', 2)], [n_('A4', 2), n_('G4'), n_('F#4')], [n_('G4', 4)]])
    T = part('Tenor', [[n_('G4')], [n_('D4', 2), n_('D4', 2)], [n_('D4', 2), n_('E4'), n_('C4')], [n_('D4', 2), n_('D4', 2)]],
             clef.Treble8vbClef())
    B = part('Bass', [[n_('G3')], [n_('B2', 2), n_('C3', 2)], [n_('F#2', 2), n_('C#3'), n_('A2')], [n_('G2', 4)]], clef.BassClef())
    R = part('Piano R', [[ch(['B4', 'D5'])], [ch(['G4', 'B4', 'D5', 'G5'], 2), ch(['A4', 'C5', 'E5'], 2)],
                         [ch(['F#4', 'A4', 'D5'], 4)], [ch(['G4', 'B4', 'D5'], 4)]])
    L = part('Piano L', [[n_('G2')], [ch(['G2', 'D3'], 2), ch(['A2', 'E3'], 2)], [ch(['D2', 'A2'], 4)], [ch(['G1', 'G2'], 4)]],
             clef.BassClef())
    for p in (S, A, T, B, R, L):
        m0 = p.getElementsByClass(stream.Measure)[0]
        m0.number = 0
        m0.paddingLeft = 3.0
        s.append(p)
    return s


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else 'fixtures'
    os.makedirs(out, exist_ok=True)
    for name, fn in (('chords', chords), ('voices', voices), ('rhythm', rhythm), ('satb', satb)):
        sc = fn()
        path = os.path.join(out, f'{name}.musicxml')
        sc.write('musicxml', fp=path)
        print('wrote', path)
        exe = next((x for x in ('mscore3', 'mscore', 'musescore') if subprocess.run(['which', x], capture_output=True).returncode == 0), None)
        if exe:
            r = subprocess.run([exe, '-o', path[:-9] + '.pdf', path], capture_output=True, text=True,
                               env=dict(os.environ, QT_QPA_PLATFORM='offscreen'), timeout=180)
            print('  engraved' if r.returncode == 0 else f'  MuseScore failed: {r.stderr[-200:]}')


if __name__ == '__main__':
    main()
