"""tesseract, called the one way: a program not there, or failing, stops the step and says why (its empty output
would read as a page without words: voice names, tempo marks, lyrics and titles lost without a word). A language
asked for (-l) whose pack is not installed is no failure of the run: the text is not read (None, never an empty
text), the step says so on stderr, and run.py says it in out/report.md and run.log and ends with NO_TEXT.

The language files are read from CSA_TESSDATA where it is set (a folder of their own, pinned by dev/tessdata.json:
dev/tessdata.py fetches them), else from tesseract's own folder."""
import hashlib, json, os, shutil, subprocess, sys
from common import die

_LANGS = {}
_SAID = set()
MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev', 'tessdata.json')


def data_dir():
    """the folder of the language files given in CSA_TESSDATA, or None (tesseract's own)"""
    return os.environ.get('CSA_TESSDATA') or None


def command():
    d = data_dir()
    return ['tesseract'] + (['--tessdata-dir', d] if d else [])


def installed():
    """the language packs tesseract has (tesseract --list-langs), [] where tesseract is not there"""
    key = data_dir()
    if key not in _LANGS:
        try:
            r = subprocess.run(command() + ['--list-langs'], capture_output=True, text=True, timeout=60)
            lines = (r.stdout + r.stderr).splitlines()
            _LANGS[key] = sorted(x.strip() for x in lines if x.strip() and not x.startswith('List of'))
        except (OSError, subprocess.TimeoutExpired):
            _LANGS[key] = []
    return _LANGS[key]


def described():
    """the language packs and where each comes from, for run.log: the folder, then each pack with the source the
    manifest names for it where the file is the manifest's (its sha256), else what it is not"""
    d = data_dir(); langs = installed()
    if not langs:
        return None
    try:
        files = json.load(open(MANIFEST))['files']
    except (OSError, ValueError, KeyError):
        files = {}
    out = []
    for x in langs:
        e = files.get(x); p = os.path.join(d, x + '.traineddata') if d else None
        if not d:
            out.append(x)
            continue
        if not e:
            out.append(f'{x} (not in dev/tessdata.json)')
            continue
        h = hashlib.sha256()
        try:
            with open(p, 'rb') as f:
                for b in iter(lambda: f.read(1 << 20), b''):
                    h.update(b)
        except OSError:
            out.append(f'{x} (not read)')
            continue
        out.append(f'{x} ({e["from"]})' if h.hexdigest() == e['sha256'] else f'{x} (NOT the file dev/tessdata.json names)')
    return (f'from {d} (CSA_TESSDATA): ' if d else "from tesseract's own folder: ") + ', '.join(out)


def lacking(lang):
    """the packs of lang ('eng', 'chi_tra+eng') that tesseract does not have"""
    have = installed()
    return [x for x in (lang or '').split('+') if x and x not in have]


def tesseract(args, who, data=None):
    """tesseract's stdout (bytes) for tesseract ARGS (data on stdin where args read 'stdin'), or None where a language
    pack asked for with -l is not installed"""
    if shutil.which('tesseract') is None:
        die(f'{who}: tesseract not found: install tesseract, then run again')
    if data_dir() and not os.path.isdir(data_dir()):
        die(f'{who}: CSA_TESSDATA={data_dir()} is no folder: python dev/tessdata.py fetch --dir {data_dir()}')
    lang = args[args.index('-l') + 1] if '-l' in args else 'eng'
    miss = lacking(lang)
    if miss:
        if tuple(miss) not in _SAID:
            _SAID.add(tuple(miss))
            print(f'TEXT NOT READ: tesseract has no language pack {", ".join(miss)} ({who}; installed: '
                  f'{", ".join(installed()) or "none"}; to add it: python dev/tessdata.py add {" ".join(miss)} '
                  f'--dir FOLDER, then run with CSA_TESSDATA=FOLDER)', file=sys.stderr)
        return None
    r = subprocess.run(command() + list(args), input=data, capture_output=True)
    gone = [x.split("Can't open", 1)[1].strip() for x in r.stderr.decode('utf-8', 'replace').splitlines() if "read_params_file: Can't open" in x]
    if gone:
        # a config (the output format: tsv) tesseract did not find: it writes plain text instead and ends with 0
        die(f'{who}: tesseract has no config {", ".join(gone)} in its folder ({data_dir() or "its own"})'
            + (f': python dev/tessdata.py configs --from TESSERACT_FOLDER --dir {data_dir()}' if data_dir() else ''))
    if r.returncode:
        last = r.stderr.decode('utf-8', 'replace').strip().splitlines()
        die(f'{who}: tesseract failed ({r.returncode})' + (f': {last[-1]}' if last else ''))
    return r.stdout
