"""Environment check: what this machine can do, before promising anything to the user.

usage: doctor.py [--json]
Prints a capability matrix: core (required), optional (enables a route) and what each missing piece blocks.
Exit 0 if every CORE item is present, 3 otherwise. Nothing is installed automatically.
"""
import argparse, importlib, json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))

CORE_PY = {'numpy': 'numpy', 'scipy': 'scipy', 'cv2': 'opencv-python-headless', 'PIL': 'pillow', 'pypdf': 'pypdf',
           'reportlab': 'reportlab', 'music21': 'music21', 'mido': 'mido'}
CORE_BIN = {'pdftoppm': 'poppler-utils', 'pdftotext': 'poppler-utils', 'pdfimages': 'poppler-utils'}


def version(mod):
    try:
        m = importlib.import_module(mod)
        return getattr(m, '__version__', None) or getattr(m, 'VERSION', None) or 'ok'
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    rep = dict(python=sys.version.split()[0], core={}, optional={}, blocks=[])
    for mod, pkg in CORE_PY.items():
        rep['core'][pkg] = str(version(mod)) if version(mod) else None
    for b, pkg in CORE_BIN.items():
        rep['core'][b] = shutil.which(b)
    from omr import find_audiveris, find_homr, tessdata
    opt = rep['optional']
    opt['audiveris (OMR, full score + piano)'] = find_audiveris()
    opt['homr (OMR, second opinion)'] = find_homr()
    opt['tesseract (lyric OCR)'] = shutil.which('tesseract')
    td = tessdata()
    langs = []
    if shutil.which('tesseract'):
        out = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True).stdout.splitlines()
        langs = [x.strip() for x in out[1:] if x.strip()]
    opt['tesseract languages'] = ','.join(langs[:30]) or None
    opt['tessdata dir'] = td
    opt['espeak-ng (IPA draft)'] = shutil.which('espeak-ng')
    opt['MuseScore (re-engraving check)'] = (os.environ.get('MSCORE') if os.environ.get('MSCORE') and os.path.exists(os.environ['MSCORE']) else None) or next(
        (shutil.which(n) for n in ('mscore4portable', 'mscore4', 'MuseScore4', 'mscore', 'musescore', 'mscore3') if shutil.which(n)), None)
    opt['fluidsynth (audio render)'] = shutil.which('fluidsynth')
    sf = [p for p in ('/usr/share/sounds/sf2/FluidR3_GM.sf2', '/usr/share/soundfonts/default.sf2') if os.path.exists(p)]
    opt['GM soundfont'] = sf[0] if sf else None
    try:
        from common import register_text_font
        f, p = register_text_font('DOCTOR', '漢字臺語', None, 'zh-tw')
        opt['embeddable CJK font'] = p if f else None
        f, p = register_text_font('DOCTOR2', 'ʰĩŋ̍əʔɔ', None, None)
        opt['IPA font'] = p if f else None
    except Exception as ex:
        opt['embeddable CJK font'] = None
    missing_core = [k for k, v in rep['core'].items() if not v]
    if missing_core:
        rep['blocks'].append(f'CORE missing {missing_core}: nothing works - pip install {" ".join(sorted(set(CORE_PY.values())))}; '
                             'apt/brew install poppler')
    if not opt['audiveris (OMR, full score + piano)']:
        rep['blocks'].append('no Audiveris: piano/polyphonic MIDI only through the CV route (detect.py + rhythm.py), '
                             'which needs typed rhythms - see references/omr.md for installation')
    if not opt['tesseract (lyric OCR)']:
        rep['blocks'].append('no tesseract: lyrics must be typed (lyrics.py set)')
    if not opt['embeddable CJK font']:
        rep['blocks'].append('no embeddable CJK TrueType font: Chinese text is drawn as images (not searchable) - '
                             'install e.g. fonts-wqy-zenhei')
    if a.json:
        print(json.dumps(rep, indent=1, ensure_ascii=False))
    else:
        print(f"python {rep['python']}")
        for sec in ('core', 'optional'):
            print(f'--- {sec}')
            for k, v in rep[sec].items():
                print(f"  {'OK ' if v else '-- '} {k:38s} {v or 'missing'}")
        for b in rep['blocks']:
            print('BLOCKS:', b)
    sys.exit(3 if missing_core else 0)


if __name__ == '__main__':
    main()
