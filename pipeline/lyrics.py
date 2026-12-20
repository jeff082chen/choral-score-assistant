#!/usr/bin/env python3
"""Read the lyric line under every voice staff and attach each syllable to its note. Rules and OCR only.

usage: lyrics.py JOB.json [--lang eng] [--verse 0] [--roman-band N --roman-lang LANG]
writes: work/lyric_notes.json     the sung notes of every voice staff with their x position (from fused.json)
        work/lyrics.json          per staff: text line found, syllables (text, x, note id, alignment), from
                                  lyrics_detect.py detect (text band under the staff -> tesseract ->
                                  order-preserving alignment of syllables to notes)
The text is an OCR draft (status "ocr"). --roman-band reads a second printed line (a romanisation printed under
or above the lyric line, counted from the lyric line) and pairs it with the syllables.
"""
import argparse, json, os, subprocess, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import lyric_text  # noqa: E402


def staff_notes(fused, voices):
    """one record per voice staff of every system, in the format lyrics_detect.py reads"""
    recs = []; bar0 = 0
    for si, s in enumerate(fused['systems']):
        if si:
            bar0 += fused['systems'][si - 1]['ncol']
        for k, st in enumerate(s['staves']):
            role = voices['systems'][si]['staves'][k]
            if not lyric_text.sung_staff(role):
                continue
            sp = st['spacing']; notes = []; tied = set()
            for c, b in enumerate(st['bars']):
                xa, xb = s['extents'][c]; L = F(b['L']) if b.get('L') else F(4)
                other = {str(e['onset']): e.get('pos') for e in (BAR.reading(b, 'homr') or []) if e.get('pos')}
                for j, e in enumerate(sorted(BAR.adopted(b), key=lambda e: F(e['onset']))):
                    if e['rest'] or not e['pitches']:
                        tied = set(); continue
                    pos = e.get('pos') or other.get(str(e['onset']))
                    x = pos[0] if pos else xa + 1.5 * sp + float(F(e['onset']) / L) * (xb - xa - 2.5 * sp)
                    ps = {tuple(p) for p in e['pitches']}
                    notes.append(dict(id=f'p{s["page"]}.s{s["system"]}.st{k}.b{c}.e{j}', x=float(x),
                                      tie_prev=bool(ps) and ps <= tied, measured=bool(pos),
                                      bar=bar0 + c, onset=str(F(e['onset']))))
                    tied = {tuple(p) for p, t in zip(e['pitches'], e.get('ties') or []) if t}
            recs.append(dict(sid=f'p{s["page"]}.s{s["system"]}.st{k}', part='+'.join(role['voices']), page=s['page'],
                             x0=st['x0'], x1=st.get('x1', s['extents'][-1][1]), s=sp,
                             segs=[[st['x0'], st['top'], sp], [st.get('x1', s['extents'][-1][1]), st['top'], sp]],
                             notes=notes, read=st.get('lyric_text')))
    return recs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--lang', default='eng'); ap.add_argument('--verse', type=int, default=0)
    ap.add_argument('--roman-band', type=int); ap.add_argument('--roman-lang', default='eng')
    a = ap.parse_args()
    from common import load_job, wpath
    job = load_job(a.job); work = wpath(job)
    fused = BAR.fusion(work); voices = json.load(open(os.path.join(work, 'voices.json')))
    recs = staff_notes(fused, voices)
    dump_atomic(recs, os.path.join(work, 'lyric_notes.json'))
    cmd = [sys.executable, os.path.join(HERE, 'lyrics_detect.py'), 'detect', a.job, '--notes', 'lyric_notes.json', '--lang', a.lang,
           '--verse', str(a.verse), '--source', 'auto', '--out', 'lyrics.json']
    if a.roman_band is not None:
        cmd += ['--roman-band', str(a.roman_band), '--roman-lang', a.roman_lang]
    r = subprocess.run(cmd, capture_output=True, text=True)
    sys.stdout.write(r.stdout[-3000:]); sys.stderr.write(r.stderr[-2000:])
    path = os.path.join(work, 'lyrics.json')
    if os.path.exists(path):
        d = json.load(open(path))
        n = sum(len(v['syllables']) for v in d.values()); ok = sum(t.get('align') == 'ok' for v in d.values() for t in v['syllables'])
        print(json.dumps(dict(staves=len(recs), staves_with_text=sum(bool(v['syllables']) for v in d.values()),
                              syllables=n, aligned=ok, notes=sum(len(r['notes']) for r in recs))))


if __name__ == '__main__':
    main()
