#!/usr/bin/env python3
"""From a PDF to practice MIDI and mp3 for every voice, with local tools only.

usage: run.py SCORE.pdf OUT_DIR [--pages 3-12] [--model qwen3.8:27b-q4_K_M | --no-model] [--tempo 96]
              [--homr /path/to/homr] [--lang eng] [--program 0]

Steps (each one is skipped when its result is already there, so an interrupted run can be started again):
  1 render the pages                      skill/scripts/render.py
  2 find the staves in the image          skill/scripts/staves.py
  3 read the pages with Audiveris         skill/scripts/omr.py run --engine audiveris
  4 read the pages with homr              skill/scripts/omr.py run --engine homr
  5 fuse the two readings by rule         pipeline/fuse.py
  6 find and name the voices              pipeline/voices.py        (tesseract)
  7 let the local model settle the rest   pipeline/arbitrate.py     (Ollama; skipped with --no-model or when the
                                                                     server does not answer)
  8 write MIDI and mp3                    pipeline/export.py        (fluidsynth, ffmpeg)
OUT_DIR gets job.json, work/ (intermediate data), out/midi, out/audio and out/report.md.
"""
import argparse, collections, json, os, shutil, subprocess, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.join(HERE, '..', 'skill', 'scripts')


def step(name, cmd, env=None, ok_codes=(0,)):
    print(f'== {name}', flush=True)
    r = subprocess.run(cmd, env=env)
    if r.returncode not in ok_codes:
        sys.exit(f'step failed ({r.returncode}): {name}')
    return r.returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pdf'); ap.add_argument('out'); ap.add_argument('--pages', default='')
    ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--no-model', action='store_true')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--tempo', type=float)
    ap.add_argument('--homr'); ap.add_argument('--lang', default='eng'); ap.add_argument('--program', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    pdf = os.path.join(a.out, 'score.pdf')
    if not os.path.exists(pdf):
        shutil.copy(a.pdf, pdf)
    job = os.path.join(a.out, 'job.json')
    if not os.path.exists(job):
        json.dump(dict(pdf='score.pdf', source=dict(kind='pdf'), work='work', pages=a.pages, dpi=300), open(job, 'w'))
    py = sys.executable
    env = dict(os.environ)
    homr = a.homr or shutil.which('homr') or os.environ.get('CSA_HOMR')
    if homr:
        env['CSA_HOMR'] = homr
    pg = ['--pages', a.pages] if a.pages else []
    step('1 render', [py, os.path.join(SK, 'render.py'), job] + pg)
    step('2 staves', [py, os.path.join(SK, 'staves.py'), job, '--no-overview'] + pg)
    # a page an engine cannot read is reported by exit code 1; the other engine still covers it
    step('3 audiveris', [py, os.path.join(SK, 'omr.py'), 'run', job, '--engine', 'audiveris', '--jobs', str(a.jobs)] + pg,
         env, ok_codes=(0, 1))
    step('4 homr', [py, os.path.join(SK, 'omr.py'), 'run', job, '--engine', 'homr', '--jobs', '1'] + pg, env, ok_codes=(0, 1))
    step('5 fuse', [py, os.path.join(HERE, 'fuse.py'), job] + pg)
    step('6 voices', [py, os.path.join(HERE, 'voices.py'), job, '--lang', a.lang])
    used_model = False
    if not a.no_model:
        try:
            urllib.request.urlopen(a.host.rstrip('/') + '/api/tags', timeout=5).read()
            step('7 arbitrate', [py, os.path.join(HERE, 'arbitrate.py'), job, '--model', a.model, '--host', a.host])
            used_model = True
        except Exception as e:
            print(f'== 7 arbitrate skipped: no Ollama server at {a.host} ({type(e).__name__})')
    ex = [py, os.path.join(HERE, 'export.py'), job, '--out', os.path.join(a.out, 'out'), '--program', str(a.program)]
    if a.tempo:
        ex += ['--tempo', str(a.tempo)]
    step('8 export', ex)
    report(a.out, used_model, a.model)


def report(out, used_model, model):
    fused = json.load(open(os.path.join(out, 'work', 'fused.json')))
    voices = json.load(open(os.path.join(out, 'work', 'voices.json')))
    exp = json.load(open(os.path.join(out, 'out', 'export_report.json')))
    st = collections.Counter(); unc = []
    bar0 = 0
    for si, s in enumerate(fused['systems']):
        for k, x in enumerate(s['staves']):
            role = voices['systems'][si]['staves'][k]
            if role['role'] != 'voice':
                continue
            for c, b in enumerate(x['bars']):
                st[b['status']] += 1
                if b['status'] in ('prior', 'single-invalid', 'missing') or b.get('model_says_neither'):
                    unc.append((bar0 + c + 1, '+'.join(role['voices']), s['page'], b['status']))
        bar0 += s['ncol']
    n = sum(st.values())
    L = ['# Run report', '',
         f'- Voices: {", ".join(voices["voices"])}', f'- Bars: {exp["bars"]} written, {exp["bars_played"]} played with repeats',
         f'- Tempo: {exp["tempo"]} ({exp["tempo_source"]}); marks at bars {exp["tempo_marks"]}',
         f'- Fermatas: {exp["fermatas"]}; repeat ends at bars {[i + 1 for i in exp["repeats"]]}',
         f'- Files: {exp["midi_files"]} MIDI, {exp["audio_files"]} mp3', '',
         '## How each voice bar was decided', '',
         '| decision | bars | share |', '|---|---|---|']
    names = dict(agree='both engines agree', **{'rule-length': 'bar length rule', 'rule-doubling': 'doubling rule',
                 'model': 'local model' if used_model else 'local model (not run)', 'prior': 'fixed preference (unchecked)',
                 'single': 'one engine only', 'single-invalid': 'one engine only, wrong length', 'missing': 'no reading'})
    for k, v in st.most_common():
        L.append(f'| {names.get(k, k)} | {v} | {100 * v / n:.1f}% |')
    L += ['', f'Local model: {model if used_model else "not used"}.', '', '## Bars to check by ear or eye', '']
    L += [f'- bar {b} {v} (page {p}): {s}' for b, v, p, s in unc] or ['- none']
    L += ['', '## Layout notes', ''] + [f'- page {f["page"]}: {f["note"]}' for f in voices['flags']] or ['- none']
    L += [f'- page {s["page"]} system {s["system"] + 1}: {c}' for s in fused['systems'] for c in s['conflicts']]
    open(os.path.join(out, 'out', 'report.md'), 'w').write('\n'.join(L) + '\n')
    print('report:', os.path.join(out, 'out', 'report.md'))


if __name__ == '__main__':
    main()
