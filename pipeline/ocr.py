"""tesseract, called the one way: a program not there, or failing, stops the step and says why (its empty output
would read as a page without words: voice names, tempo marks, lyrics and titles lost without a word). A language
asked for (-l) whose pack is not installed is no failure of the run: the text is not read (None, never an empty
text), the step says so on stderr, and run.py says it in out/report.md and run.log and ends with NO_TEXT."""
import shutil, subprocess, sys
from common import die

_LANGS = {}
_SAID = set()


def installed():
    """the language packs tesseract has (tesseract --list-langs), [] where tesseract is not there"""
    if 'v' not in _LANGS:
        try:
            r = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True, timeout=60)
            lines = (r.stdout + r.stderr).splitlines()
            _LANGS['v'] = sorted(x.strip() for x in lines if x.strip() and not x.startswith('List of'))
        except (OSError, subprocess.TimeoutExpired):
            _LANGS['v'] = []
    return _LANGS['v']


def lacking(lang):
    """the packs of lang ('eng', 'chi_tra+eng') that tesseract does not have"""
    have = installed()
    return [x for x in (lang or '').split('+') if x and x not in have]


def tesseract(args, who, data=None):
    """tesseract's stdout (bytes) for tesseract ARGS (data on stdin where args read 'stdin'), or None where a language
    pack asked for with -l is not installed"""
    if shutil.which('tesseract') is None:
        die(f'{who}: tesseract not found: install tesseract, then run again')
    lang = args[args.index('-l') + 1] if '-l' in args else 'eng'
    miss = lacking(lang)
    if miss:
        if tuple(miss) not in _SAID:
            _SAID.add(tuple(miss))
            print(f'TEXT NOT READ: tesseract has no language pack {", ".join(miss)} ({who}; installed: '
                  f'{", ".join(installed()) or "none"})', file=sys.stderr)
        return None
    r = subprocess.run(['tesseract'] + list(args), input=data, capture_output=True)
    if r.returncode:
        last = r.stderr.decode('utf-8', 'replace').strip().splitlines()
        die(f'{who}: tesseract failed ({r.returncode})' + (f': {last[-1]}' if last else ''))
    return r.stdout
