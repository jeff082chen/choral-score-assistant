"""The external programs the steps run, and their versions, for the record of a run (run.py writes them at the head
of OUT/run.log) and of a baseline (its README: python pipeline/tools.py [--model M] [--grace-model M]).
A program that is not there is written as missing: a run without it fails at the step that needs it (render.py,
lyrics_detect.py and the others say which program), and the record says why. Nothing here fails for a program not
there: the engines are looked for as omr.py looks for them (a name on PATH or a file that exists), and a program
that does not answer within 60 s is written as missing.
run.py adds one block to OUT/run.log on every run of a folder (appended: the record of a folder holds every run's)."""
import argparse, os, plistlib, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def first_line(cmd):
    """the first line a program prints about itself (on stdout or stderr), or None where it cannot be run"""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired):
        return None
    out = (r.stdout or '') + (r.stderr or '')
    return next((ln.strip() for ln in out.splitlines() if ln.strip()), None)


def audiveris_version(exe):
    """Audiveris' version from the app's Info.plist where it is an app; else where it is"""
    m = re.match(r'(.*\.app)/', exe or '')
    if m and os.path.exists(os.path.join(m.group(1), 'Contents', 'Info.plist')):
        with open(os.path.join(m.group(1), 'Contents', 'Info.plist'), 'rb') as f:
            info = plistlib.load(f)
        return f"Audiveris {info.get('CFBundleShortVersionString') or info.get('CFBundleVersion')} ({exe})"
    return f'Audiveris at {exe}' if exe else None


def homr_version(exe):
    """homr's version from the package metadata of the Python its launcher runs; else where it is"""
    if not exe:
        return None
    try:
        head = open(exe, 'rb').readline().decode('utf-8', 'replace')
    except OSError:
        head = ''
    py = head[2:].strip().split()[0] if head.startswith('#!') else None
    v = first_line([py, '-c', "import importlib.metadata as m; print(m.version('homr'))"]) if py else None
    return f'homr {v} ({exe})' if v and re.match(r'^[\w.+-]+$', v) else f'homr at {exe}'


def audiveris_number(exe):
    """the version alone, for comparison; None where it cannot be told"""
    m = re.match(r'Audiveris (\S+) \(', audiveris_version(exe) or '')
    return m.group(1) if m and m.group(1) != 'None' else None


def homr_number(exe):
    """the version alone, for comparison; None where it cannot be told"""
    m = re.match(r'homr (\S+) \(', homr_version(exe) or '')
    return m.group(1) if m else None


def soundfont(given=None):
    """the sound font export.py would take (given: run.py's --soundfont), with its size (a bank of the same name can differ)"""
    from export import find_soundfont
    p = find_soundfont(given)
    return p and f'{p} ({os.path.getsize(p)} bytes)'


def versions(model=None, grace_model=None, homr=None, sf=None):
    """-> [(program, its version or 'missing')], in the order the steps use them"""
    import omr, ocr
    rows = [('poppler (pdftotext)', first_line(['pdftotext', '-v'])),
            ('poppler (pdftoppm)', first_line(['pdftoppm', '-v'])),
            ('poppler (pdfimages)', first_line(['pdfimages', '-v'])),
            ('tesseract', first_line(['tesseract', '--version'])),
            ('tesseract languages', ocr.described()),
            ('audiveris', audiveris_version(omr.find_audiveris())),
            ('homr', homr_version(homr or omr.find_homr())),
            ('fluidsynth', first_line(['fluidsynth', '--version'])),
            ('ffmpeg', first_line(['ffmpeg', '-version'])),
            ('sound font', soundfont(sf))]
    rows += [('ollama model', model or '(none: --no-model)'), ('ollama grace model', grace_model or '(none: --no-model)')]
    return [(k, v or 'missing') for k, v in rows]


def block(model=None, grace_model=None, homr=None, sf=None):
    return '\n'.join(['external programs:'] + [f'  {k}: {v}' for k, v in versions(model, grace_model, homr, sf)]) + '\n'


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--model'); ap.add_argument('--grace-model')
    a = ap.parse_args()
    sys.stdout.write(block(a.model, a.grace_model))
