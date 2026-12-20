#!/usr/bin/env python3
"""Print note names over the notes of chosen voices, on a copy of the pages.

usage: annotate.py JOB.json --voices S,A [--style letter|fixed|movable|jianpu] [--out OUT.pdf] [--dpi 200]

Needs work/fused.json and work/voices.json. A name is placed above its notehead: at the position homr measured for
the note, or, where only Audiveris read the bar, at a position estimated from the note's time inside the bar
(drawn in grey so that it is recognisable as estimated). Chords are written top note first.
movable = movable do from the key signature (major reading: the tonic of the key signature is do);
jianpu = scale degree numbers on the same basis.
"""
import argparse, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bars as BAR  # noqa: E402

STEPS = 'CDEFGAB'
SEMI = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
FIXED = dict(C='Do', D='Re', E='Mi', F='Fa', G='Sol', A='La', B='Si')
MOVABLE = ['do', 'di', 're', 'ri', 'mi', 'fa', 'fi', 'sol', 'si', 'la', 'li', 'ti']
MOVABLE_FLAT = {1: 'ra', 3: 'me', 6: 'se', 8: 'le', 10: 'te'}
JIANPU = ['1', '#1', '2', '#2', '3', '4', '#4', '5', '#5', '6', '#6', '7']
JIANPU_FLAT = {1: 'b2', 3: 'b3', 6: 'b5', 8: 'b6', 10: 'b7'}
ACC = {0: '', 1: '#', -1: 'b', 2: 'x', -2: 'bb'}


def tonic_pc(fifths):
    return (7 * fifths) % 12


def name_in_bar(p, style, st, b):
    """the name of a note of bar b of staff st: in the key in force in the bar, the staff's key unless the key changed
    inside the system (fuse.system_key: the bar's key)"""
    return name(p, style, b.get('key', st.get('key')))


def name(p, style, key):
    step, alter, _octave = p[0], int(p[1]), int(p[2])
    if style == 'letter':
        return step + ACC.get(alter, '')
    if style == 'fixed':
        return FIXED[step] + ACC.get(alter, '')
    deg = (SEMI[step] + alter - tonic_pc(key or 0)) % 12
    flat = alter < 0
    if style == 'movable':
        return MOVABLE_FLAT.get(deg, MOVABLE[deg]) if flat else MOVABLE[deg]
    return JIANPU_FLAT.get(deg, JIANPU[deg]) if flat else JIANPU[deg]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--voices', required=True); ap.add_argument('--style', default='letter')
    ap.add_argument('--out'); ap.add_argument('--dpi', type=int, default=200)
    a = ap.parse_args()
    from PIL import Image, ImageDraw, ImageFont
    from common import load_job, wpath
    job = load_job(a.job); work = wpath(job)
    fused = BAR.fusion(work); vj = json.load(open(os.path.join(work, 'voices.json')))
    info = json.load(open(os.path.join(work, 'page_info.json')))
    want = set(a.voices.split(','))
    font_path = next((p for p in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/System/Library/Fonts/Helvetica.ttc',
                                  '/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/Library/Fonts/Arial.ttf') if os.path.exists(p)), None)
    rpath = os.path.join(work, 'roman.json')         # romanisation of lyrics in another script (pipeline/roman.py)
    roman = json.load(open(rpath)) if os.path.exists(rpath) else {}
    roman_font = next((p for p in ('/System/Library/Fonts/Supplemental/Arial Unicode.ttf', '/Library/Fonts/Arial Unicode.ttf',
                                   '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf') if os.path.exists(p)), font_path)
    pages, counts = [], dict(measured=0, estimated=0)
    for p in fused['pages']:
        img = Image.open(os.path.join(work, 'pages', f'p-{p:03d}.png')).convert('RGB')
        dr = ImageDraw.Draw(img)
        for si, s in enumerate(fused['systems']):
            if s['page'] != p:
                continue
            for k, st in enumerate(s['staves']):
                vs = vj['systems'][si]['staves'][k]['voices']
                if not want & set(vs):
                    continue
                sp = st['spacing']
                font = ImageFont.truetype(font_path, int(1.5 * sp)) if font_path else ImageFont.load_default()
                rm = roman.get(f'p{p}.s{s["system"]}.st{k}')
                if rm:      # under each character; a line that could not be placed starts at the left end, in grey
                    rf = ImageFont.truetype(roman_font, int(0.95 * sp)) if roman_font else ImageFont.load_default()
                    if rm['placed']:
                        for it in rm['items']:
                            txt = it['pron'] + ('?' if it.get('unsure') else '')       # a choice among readings, or a guess
                            w = dr.textlength(txt, font=rf)
                            dr.text((it['x'] - w / 2, rm['y'] + 0.15 * sp), txt, fill=(70, 110, 160) if it.get('unsure') else (170, 0, 90), font=rf,
                                    stroke_width=max(1, int(sp / 12)), stroke_fill=(255, 255, 255))
                    else:
                        dr.text((rm['x0'] + 2 * sp, rm['y'] + 0.15 * sp), ' '.join(it['pron'] + ('?' if it.get('unsure') else '') for it in rm['items']),
                                fill=(120, 120, 120), font=rf, stroke_width=max(1, int(sp / 12)), stroke_fill=(255, 255, 255))
                last_x = -1e9; row = 0
                for c, b in enumerate(st['bars']):
                    xa, xb = s['extents'][c]; L = F(b['L']) or F(4)
                    other = {str(e['onset']): e.get('pos') for e in (BAR.reading(b, 'homr') or []) if e.get('pos')}
                    for e in sorted(BAR.adopted(b), key=lambda e: F(e['onset'])):
                        if e['rest'] or not e['pitches']:
                            continue
                        pos = e.get('pos') or other.get(str(e['onset']))
                        if pos:
                            x, est = pos[0], False
                        else:
                            x, est = xa + 1.5 * sp + float(F(e['onset']) / L) * (xb - xa - 2.5 * sp), True
                        counts['estimated' if est else 'measured'] += 1
                        ps = sorted(e['pitches'], key=lambda q: -(12 * int(q[2]) + SEMI[q[0]] + int(q[1])))
                        txt = '/'.join(name_in_bar(q, a.style, st, b) for q in ps)
                        w = dr.textlength(txt, font=font)
                        # two rows so that names of close notes do not overlap
                        row = 1 - row if x - w / 2 < last_x + 0.3 * sp else 0
                        y = st['top'] - (2.6 + 1.6 * row) * sp
                        # notes above the staff push the name higher
                        if pos and pos[1] < st['top'] - sp:
                            y = min(y, pos[1] - 2.8 * sp)
                        dr.text((x - w / 2, y), txt, fill=(120, 120, 120) if est else (0, 70, 200), font=font,
                                stroke_width=max(1, int(sp / 10)), stroke_fill=(255, 255, 255))
                        last_x = x + w / 2
        k = a.dpi / float(info[str(p)]['dpi'])
        if k < 1:
            img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
        pages.append(img)
    gdir = os.path.join(work, 'guide')          # the lyric guide (pipeline/guide.py) follows the music
    guide = [Image.open(os.path.join(gdir, f)).convert('RGB') for f in sorted(os.listdir(gdir))] if os.path.isdir(gdir) else []
    pages += guide
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out', f'note-names_{"-".join(sorted(want))}_{a.style}.pdf')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=a.dpi)
    print(json.dumps(dict(out=out, pages=len(pages), guide_pages=len(guide), names=counts)))


if __name__ == '__main__':
    main()
