#!/usr/bin/env python3
"""The notes of the MIDI files in a snapshot (dev/snapshot.py), and what differs between two versions of them. The one
place where the times of a snapshot are read: every comparison of a regression takes the notes from here.

  midi_notes.py OLD NEW [--as A=A1 ...]     two folders of one job; --as: a voice that is called otherwise in NEW

A snapshot keeps for every message its time from the beginning of the track in ticks, not the step from the message
before. Adding those times up gives numbers that look like times and are none; three comparisons did so once.
"""
import argparse, collections, json, os, sys


def notes(midi):
    """a snapshot of a MIDI file, or its path -> [(start, end, pitch, velocity)] of all tracks, in ticks from the beginning, sorted.
    A pitch struck again on its channel while it sounds ends there. A track whose times go back is refused: those are steps"""
    if not isinstance(midi, dict):
        with open(midi) as f:
            midi = json.load(f)
    out = []
    for tr in midi['tracks']:
        on, last = {}, 0
        for t, m in tr:
            if t < last:
                raise ValueError(f'a time before the one before it ({t} after {last}): not a snapshot, whose times count from the beginning')
            last = t
            if m['type'] not in ('note_on', 'note_off'):
                continue
            k = m.get('channel', 0), m['note']
            if k in on:
                a, v = on.pop(k); out.append((a, t, m['note'], v))
            if m['type'] == 'note_on' and m['velocity']:
                on[k] = t, m['velocity']
        if on:
            raise ValueError(f'notes that never end: {sorted(on)}')
    return sorted(out)


def strikes(ns):
    """how often each pitch begins at each time"""
    return collections.Counter((a, p) for a, _, p, _ in ns)


def sounding(ns):
    """pitch -> the stretches in which it sounds, joined where they touch"""
    out = {}
    for a, b, p, _ in ns:
        r = out.setdefault(p, [])
        if r and a <= r[-1][1]:
            r[-1][1] = max(r[-1][1], b)
        else:
            r.append([a, b])
    return {p: [tuple(x) for x in r] for p, r in out.items()}


def differ(old, new):
    """two lists of notes -> dict(lost, gained: strikes only one has, [(start, pitch, how often)]; sounding: the same pitches sound at the same times; same: the same notes)"""
    a, b = strikes(old), strikes(new)
    told = lambda c: [(t, p, n) for (t, p), n in sorted(c.items())]
    return dict(lost=told(a - b), gained=told(b - a), sounding=sounding(old) == sounding(new), same=sorted(old) == sorted(new))


def without(ns, start, length):
    """the notes with one stretch of time taken out; None where a note reaches over either end of it"""
    end = start + length
    if any(a < x < b for a, b, *_ in ns for x in (start, end)):
        return None
    return [n for n in ns if n[1] <= start] + [(a - length, b - length, p, v) for a, b, p, v in ns if a >= end]


def files(folder):
    """voice file -> its path, of one job in a snapshot"""
    head, tail = 'out__midi__', '.mid.json'
    return {f[len(head):-len(tail)]: os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.startswith(head) and f.endswith(tail)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('old'); ap.add_argument('new'); ap.add_argument('--as', dest='renamed', nargs='*', default=[])
    a = ap.parse_args(); called = dict(x.split('=', 1) for x in a.renamed); old, new = files(a.old), files(a.new); differs = 0
    if not old and not new:
        sys.exit('no MIDI file in either folder')
    for name, path in old.items():
        to = called.get(name, name)
        if to not in new:
            print(f'{name}: only in the old one'); differs = 1; continue
        d = differ(notes(path), notes(new.pop(to))); differs |= not d['same']
        print(f'{name} -> {to}: ' + ('the same' if d['same'] else f'lost {len(d["lost"])} {d["lost"][:5]}, gained {len(d["gained"])} {d["gained"][:5]}, sounding {"alike" if d["sounding"] else "different"}'))
    for name in new:
        print(f'{name}: only in the new one'); differs = 1
    return int(differs)


if __name__ == '__main__':
    sys.exit(main())
