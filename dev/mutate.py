"""Do the tests notice when a line of the program is wrong? Each change is made in a copy of the tree, never in the tree itself.

    python dev/mutate.py CHANGES.json tests/test_a.py [tests/test_b.py ...]

CHANGES.json: [["pipeline/voices.py", "the text there, once in the file", "what to put in its place"], ...]
Exit code 1 where the tests fail without any change, or let a change pass: write the test that is missing, take the line out if it is
not needed, or write down why it stays."""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def passes(root, tests):
    """whether these tests pass there; what stops them from running at all is an error, not a change that was noticed"""
    # Python takes a compiled file for the source where time (to the second) and size are the same: a change like "x + 1" -> "x + 2"
    # would not be run, or the change before it would be. None is written, and what a test left there goes.
    for d, _, _ in list(os.walk(root)):
        if os.path.basename(d) == '__pycache__':
            shutil.rmtree(d)
    r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests], cwd=root, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    if r.returncode not in (0, 1):
        sys.exit(f'the tests did not run (pytest {r.returncode}):\n{r.stdout[-1500:]}{r.stderr[-500:]}')
    return r.returncode == 0


def main(changes, tests, root=ROOT):
    """-> the changes the tests let pass"""
    with tempfile.TemporaryDirectory(prefix='csa-mutate-') as tmp:
        copy = os.path.join(tmp, 'tree'); shutil.copytree(root, copy, ignore=shutil.ignore_patterns('.git', '__pycache__', '.pytest_cache'))
        if not passes(copy, tests):
            sys.exit('the tests fail without any change')
        missed = []
        for file, old, new in changes:
            path = os.path.join(copy, file); text = open(path, encoding='utf-8').read()
            if text.count(old) != 1:
                sys.exit(f'{file}: found {text.count(old)} times, not once: {old}')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text.replace(old, new))
            ok = passes(copy, tests); missed += [[file, old, new]] if ok else []
            print('NOT NOTICED' if ok else 'noticed', '|', file, '|', old.strip()[:70], '->', new.strip()[:70])
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text)
    return missed


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.exit(1 if main(json.load(open(sys.argv[1], encoding='utf-8')), sys.argv[2:]) else 0)
