#!/usr/bin/env python3
"""Which script the sung words of a piece are printed in: Latin letters, Han characters, Japanese or Hangul.

usage: lyric_script.py JOB.json ...   one line per job on stdout, separated by tabs; nothing is written:
       folder of the job, script (latin, han, japanese, hangul, 'undecided' or 'no words'), what tesseract said, its
       confidence, strips read
needs: work/fused.json, work/voices.json (which staves are sung), work/pages

The first text line under every sung staff of the piece (lyric_text.page_lines, the crop the lyrics are read from) is
put under the one before into one image, and tesseract is asked once for the script of that image (its osd). There is
no threshold: its answer is taken as it is, and an answer that is none of the four scripts (it takes some Latin
prints for Cyrillic or Greek), or none at all, is 'undecided', for the user to say.
Measured on the 135 development pieces with words (docs/development-log.zh-TW.md): 128 right, 3 wrong, 4 undecided."""
import argparse, io, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import bars as BAR  # noqa: E402
import lyric_text, lyrics_detect as LD, ocr  # noqa: E402
from common import binarize, load_job, wpath  # noqa: E402

# what tesseract calls a script -> the script; the language whose file reads it
SCRIPTS = {'Latin': 'latin', 'Han': 'han', 'HanS': 'han', 'HanT': 'han', 'Japanese': 'japanese', 'Hiragana': 'japanese',
           'Katakana': 'japanese', 'Hangul': 'hangul', 'Korean': 'hangul'}
LANG = {'latin': 'eng', 'han': 'chi_tra', 'japanese': 'jpn', 'hangul': 'kor'}
GAP = 20                # white rows between two strips, so that the words of one do not touch those of the next
TALLEST = 32767         # tesseract reads no image with a side longer than this


def strips(job, recs):
    """the crop of the first text line under every sung staff (recs: lyric_text.staff_records), in the order of the
    piece; a staff without a text line gives none"""
    pages = {}
    for r in recs:
        pages.setdefault(r['page'], []).append(lyric_text.geometry(job, r))
    out = []
    for p, sts in sorted(pages.items()):
        gray = np.array(Image.open(os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')).convert('L'))
        for st, bands in lyric_text.page_lines(binarize(gray), sts):
            if bands:
                out.append(LD.band_crop(gray, st['x0'], st['x1'], bands[0][0], bands[0][1], st['s']))
    return [c for c in out if c.size]


def stacked(crops):
    """the strips one under the other, left edges in line; where they are too tall together for tesseract, every
    second (third, ...) of them, over the whole piece"""
    step = 1
    while sum(c.shape[0] + GAP for c in crops[::step]) > TALLEST:
        step += 1
    crops = crops[::step]
    im = np.full((sum(c.shape[0] + GAP for c in crops), max(c.shape[1] for c in crops)), 255, np.uint8)
    y = 0
    for c in crops:
        im[y:y + c.shape[0], :c.shape[1]] = c
        y += c.shape[0] + GAP
    return im, len(crops)


def detect(job, recs):
    """-> dict(script: one of LANG or None, osd: what tesseract said or None, confidence, strips: how many were read),
    or None where tesseract has no osd file"""
    crops = strips(job, recs)
    if not crops:
        return dict(script=None, osd=None, confidence=None, strips=0)
    im, n = stacked(crops)
    png = io.BytesIO()
    Image.fromarray(im).save(png, 'PNG')
    said = ocr.script_of(png.getvalue(), 'lyric_script.py (the script of the sung words)')
    if said is None:
        return None
    return dict(script=SCRIPTS.get(said[0]), osd=said[0], confidence=said[1], strips=n)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job', nargs='+')
    failed = False
    for j in ap.parse_args().job:
        job = load_job(j)
        fused, voices = BAR.fusion(wpath(job)), json.load(open(wpath(job, 'voices.json')))
        r = detect(job, lyric_text.staff_records(fused['systems'], [s['staves'] for s in voices['systems']]))
        failed |= r is None
        r = r or dict(script=None, osd='no osd file', confidence=None, strips=0)
        what = r['script'] or ('undecided' if r['strips'] else 'no words')
        print(os.path.dirname(os.path.abspath(j)), what, r['osd'] or '-', '-' if r['confidence'] is None else r['confidence'], r['strips'], sep='\t', flush=True)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
