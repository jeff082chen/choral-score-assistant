#!/usr/bin/env python3
"""tesseract's language files, kept in a folder of their own (not tesseract's, which an upgrade or reinstall of
tesseract replaces) and pinned: dev/tessdata.json names, for every file, where it comes from and its sha256.

  python dev/tessdata.py fetch --dir DIR [LANG ...]   put the files of the manifest (or these) in DIR, each checked
  python dev/tessdata.py check --dir DIR              every file of the manifest in DIR, and its sha256
  python dev/tessdata.py add LANG ...                 a language not in the manifest yet: taken from the pinned commit
                                                      of tessdata_best, checked against the git object id the commit
                                                      lists for it, its sha256 written into the manifest
  python dev/tessdata.py keep LANG ... --from DIR     a file of another folder (eng, osd, snum as the installed
                                                      tesseract has them) copied in, its sha256 written into the manifest
  python dev/tessdata.py configs --from DIR           the folders configs and tessconfigs of another folder copied in
                                                      (tesseract reads its output formats there: 'tsv' is a file of
                                                      configs), each file's sha256 written into the manifest

Then point the pipeline at DIR: CSA_TESSDATA=DIR (pipeline/ocr.py passes it to tesseract as --tessdata-dir).
Downloads only from raw.githubusercontent.com/tesseract-ocr/tessdata_best at the manifest's commit."""
import argparse, hashlib, json, os, shutil, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, 'tessdata.json')
REPO = 'tesseract-ocr/tessdata_best'


def load():
    return json.load(open(MANIFEST))


def save(m):
    with open(MANIFEST, 'w') as f:
        json.dump(m, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write('\n')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def git_blob(path):
    """the git object id of a file (what a commit's tree lists for it)"""
    h = hashlib.sha1(b'blob %d\0' % os.path.getsize(path))
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def download(commit, lang, to):
    url = f'https://raw.githubusercontent.com/{REPO}/{commit}/{lang}.traineddata'
    part = to + '.part'
    with urllib.request.urlopen(url, timeout=300) as r, open(part, 'wb') as f:
        shutil.copyfileobj(r, f)
    return part


def fetch(a):
    m = load(); os.makedirs(a.dir, exist_ok=True)
    langs = a.langs or sorted(m['files'])
    bad = [x for x in langs if x not in m['files']]
    if bad:
        sys.exit(f'not in the manifest: {", ".join(bad)} (add them first: python dev/tessdata.py add {" ".join(bad)})')
    for lang in langs:
        e = m['files'][lang]; to = os.path.join(a.dir, lang + '.traineddata')
        if os.path.exists(to) and sha256(to) == e['sha256']:
            print(f'{lang}: there'); continue
        if e['from'] != 'tessdata_best':
            sys.exit(f'{lang}: not downloaded but copied from {e["from"]}: python dev/tessdata.py keep {lang} --from DIR')
        part = download(m['commit'], lang, to)
        if sha256(part) != e['sha256']:
            os.remove(part)
            sys.exit(f'{lang}: sha256 differs from the manifest: not kept')
        os.replace(part, to); print(f'{lang}: fetched')


def check(a):
    m = load(); bad = []
    for lang, e in sorted(list(m['files'].items()) + list(m.get('configs', {}).items())):
        p = os.path.join(a.dir, lang if lang in m.get('configs', {}) else lang + '.traineddata')
        got = sha256(p) if os.path.exists(p) else None
        print(f'{lang}: ' + ('ok' if got == e['sha256'] else 'missing' if got is None else 'DIFFERS'))
        if got != e['sha256']:
            bad.append(lang)
    sys.exit(1 if bad else 0)


def add(a):
    m = load(); os.makedirs(a.dir, exist_ok=True)
    url = f'https://api.github.com/repos/{REPO}/git/trees/{m["commit"]}'
    tree = {t['path']: t['sha'] for t in json.load(urllib.request.urlopen(url, timeout=60))['tree']}
    for lang in a.langs:
        name = lang + '.traineddata'
        if name not in tree:
            sys.exit(f'{lang}: no {name} in {REPO} at {m["commit"]}')
        to = os.path.join(a.dir, name); part = download(m['commit'], lang, to)
        if git_blob(part) != tree[name]:
            os.remove(part)
            sys.exit(f'{lang}: the file differs from the one the commit lists: not kept')
        os.replace(part, to)
        m['files'][lang] = dict(sha256=sha256(to), size=os.path.getsize(to), **{'from': 'tessdata_best'})
        print(f'{lang}: added ({os.path.getsize(to)} bytes)')
    save(m)


def keep(a):
    m = load(); os.makedirs(a.dir, exist_ok=True)
    for lang in a.langs:
        src = os.path.join(a.source, lang + '.traineddata'); to = os.path.join(a.dir, lang + '.traineddata')
        shutil.copyfile(src, to)
        m['files'][lang] = dict(sha256=sha256(to), size=os.path.getsize(to), **{'from': a.note or a.source})
        print(f'{lang}: kept from {a.source}')
    save(m)


def configs(a):
    m = load(); m['configs'] = {}
    for sub in ('configs', 'tessconfigs'):
        src = os.path.join(a.source, sub); os.makedirs(os.path.join(a.dir, sub), exist_ok=True)
        for name in sorted(os.listdir(src)):
            to = os.path.join(a.dir, sub, name)
            shutil.copyfile(os.path.join(src, name), to)
            m['configs'][f'{sub}/{name}'] = {'sha256': sha256(to), 'from': a.note or a.source}
    save(m); print(f'{len(m["configs"])} files of configs and tessconfigs kept from {a.source}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name, fn in (('fetch', fetch), ('check', check), ('add', add), ('keep', keep), ('configs', configs)):
        p = sub.add_parser(name); p.set_defaults(fn=fn)
        p.add_argument('--dir', default=os.environ.get('CSA_TESSDATA'), required=not os.environ.get('CSA_TESSDATA'))
        if name != 'configs':
            p.add_argument('langs', nargs='*' if name in ('fetch', 'check') else '+')
        if name in ('keep', 'configs'):
            p.add_argument('--from', dest='source', required=True); p.add_argument('--note')
    a = ap.parse_args(); a.fn(a)
