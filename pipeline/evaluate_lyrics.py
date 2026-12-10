#!/usr/bin/env python3
"""Compare the lyric syllables read by lyrics.py with the lyrics of a reviewed MusicXML. Prints counts only.

usage: evaluate_lyrics.py JOB.json REFERENCE.musicxml --map "S=Soprano,A=Alto"
A reference syllable is the lyric text on a note (voice, bar, onset). Counted:
  found      a syllable was attached to the same note and its text is the same after normalisation
             (case, punctuation, hyphens and extension lines removed)
  wrong text a syllable was attached to that note with another text
  missing    nothing was attached to that note
  extra      a syllable attached to a note that has no lyric in the reference (or to no note at all)
Only staves that carry exactly one voice are scored.
"""
import argparse, collections, json, os, re, sys, unicodedata
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..', 'skill', 'scripts'))
import mxl


def norm(t):
    t = unicodedata.normalize('NFC', t or '').lower().replace('’', "'")
    return re.sub(r"[^\w']", '', t).replace('_', '').strip("'")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('job'); ap.add_argument('reference'); ap.add_argument('--map', required=True)
    ap.add_argument('--show', type=int, default=0)
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    notes = json.load(open(os.path.join(work, 'lyric_notes.json'))); ly = json.load(open(os.path.join(work, 'lyrics.json')))
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    ref = {p['name'] or p['id']: p['measures'] for p in mxl.read(a.reference)}
    got = {}; c = collections.Counter(); shown = 0
    where = {n['id']: (r['part'], n['bar'], n['onset']) for r in notes for n in r['notes']}
    scored = {r['sid'] for r in notes if r['part'] in pmap}
    for sid, v in ly.items():
        if sid not in scored:
            continue
        for t in v['syllables']:
            if not norm(t['text']):
                continue
            if t.get('note') in where:
                got.setdefault(where[t['note']], []).append(t['text'])
            else:
                c['extra_unattached'] += 1
    used = set()
    for voice, part in pmap.items():
        for bi, m in enumerate(ref[part]):
            for e in m['events']:
                if not e.get('lyric') or not norm(e['lyric']):
                    continue
                c['reference'] += 1
                key = (voice, bi, str(F(e['onset'])))
                if key not in got:
                    c['missing'] += 1
                elif any(norm(x) == norm(e['lyric']) for x in got[key]):
                    c['found'] += 1; used.add(key)
                else:
                    c['wrong_text'] += 1; used.add(key)
                    if shown < a.show:
                        shown += 1; print(key, repr(e['lyric']), got[key])
    c['extra_on_note_without_lyric'] = sum(1 for k in got if k not in used and k[0] in pmap)
    print(json.dumps(dict(c)))


if __name__ == '__main__':
    main()
