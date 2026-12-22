"""tesseract, called the one way: a program not there, or failing, stops the step and says why (its empty output
would read as a page without words: voice names, tempo marks, lyrics and titles lost without a word). A language
asked for (-l) whose pack is not installed is no failure of the run: the text is not read (None, never an empty
text), the step says so on stderr, and run.py says it in out/report.md and run.log and ends with NO_TEXT.

The language files are read from CSA_TESSDATA where it is set (a folder of their own, pinned by dev/tessdata.json:
dev/tessdata.py fetches them), else from tesseract's own folder."""
import hashlib, json, os, shutil, subprocess, sys
from common import die

_LANGS = {}
_FOLDER = {}
_HASHES = {}
_VERSION = []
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
            # 'List of available languages in "/opt/homebrew/share/tessdata/" (3):': the folder it reads
            _FOLDER[key] = next((x.split('"')[1] for x in lines if x.startswith('List of') and x.count('"') >= 2), key)
        except (OSError, subprocess.TimeoutExpired):
            _LANGS[key] = []
    return _LANGS[key]


def folder():
    """the folder tesseract reads its language files from: CSA_TESSDATA, or the one it names itself (its own, or
    TESSDATA_PREFIX)"""
    installed()
    return _FOLDER.get(data_dir()) or data_dir() or ''


def _sha256(path):
    st = os.stat(path)
    k = (path, st.st_size, st.st_mtime_ns)
    if k not in _HASHES:
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
        _HASHES[k] = h.hexdigest()
    return _HASHES[k]


def version():
    """the first line tesseract --version prints ('' without tesseract), asked once"""
    if not _VERSION:
        try:
            r = subprocess.run(['tesseract', '--version'], capture_output=True, text=True, timeout=60)
            _VERSION.append(((r.stdout or r.stderr).splitlines() or [''])[0].strip())
        except (OSError, subprocess.TimeoutExpired):
            _VERSION.append('')
    return _VERSION[0]


def used(lang, args):
    """what of tesseract a reading with -l lang and args depends on: its version, and the sha256 of each language
    file and each config (an output format such as tsv) it reads, from the folder it reads them from (CSA_TESSDATA,
    as command() gives it, or its own): a file changed in the same folder changes the reading"""
    d = folder(); out = [version()]
    names = [x + '.traineddata' for x in (lang or 'eng').split('+') if x] + [os.path.join('configs', a) for a in args
                                                                             if os.path.isfile(os.path.join(d, 'configs', a))]
    for n in names:
        p = os.path.join(d, n)
        out.append([n, _sha256(p) if os.path.isfile(p) else None])
    return out


def key(pixels, lang, args, *more):
    """the key a reading by tesseract is kept under: everything its result depends on. The pixels it is given (their
    hash, not where on the page they were cut: a staff that moves changes the crop), the language, its parameters,
    what of tesseract it uses (used: its version, its language files and configs, by sha256) and what the caller adds
    to the result (an offset, a scale)"""
    import numpy as np
    h = hashlib.sha256()
    h.update(json.dumps([list(pixels.shape), str(pixels.dtype), lang, list(args), used(lang, args),
                         [round(float(m), 6) for m in more]]).encode())
    h.update(np.ascontiguousarray(pixels).tobytes())
    return h.hexdigest()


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


def script_of(png, who):
    """what tesseract takes the script of an image (PNG bytes) for (its osd: Latin, Han, Japanese, Cyrillic, ...) ->
    (name, its confidence), (None, None) where it finds too few characters to say, or None where its osd file is not
    installed (tesseract says so on stderr, as for a language)"""
    got = tesseract(['stdin', '-', '-l', 'osd', '--psm', '0'], who, data=png, no_answer='Too few characters')
    if got is None:
        return None
    said = dict(x.split(':', 1) for x in got.decode('utf-8', 'replace').splitlines() if ':' in x)
    name = said.get('Script', '').strip() or None
    return name, float(said['Script confidence']) if name else None


def tesseract(args, who, data=None, no_answer=None):
    """tesseract's stdout (bytes) for tesseract ARGS (data on stdin where args read 'stdin'), or None where a language
    pack asked for with -l is not installed. no_answer: words on stderr with which tesseract fails for an image it can
    say nothing of: b'', and no failure of the run"""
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
    if r.returncode and no_answer and no_answer in r.stderr.decode('utf-8', 'replace'):
        return b''
    if r.returncode:
        last = r.stderr.decode('utf-8', 'replace').strip().splitlines()
        die(f'{who}: tesseract failed ({r.returncode})' + (f': {last[-1]}' if last else ''))
    return r.stdout
