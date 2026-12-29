#!/usr/bin/env python3
"""From a PDF to practice MIDI and mp3 for every voice, with local tools only.

usage: run.py SCORE.pdf OUT_DIR [--pages 3-12] [--model qwen3.8:27b-q4_K_M | --no-model] [--tempo 96]
              [--homr /path/to/homr] [--lang eng] [--program 0] [--programs T2=cello] [--soundfont FILE] [--names letter|fixed|movable|jianpu|none] [--romanise] [--go] [--answer "..."] [--unpitched T2,B2:1-8]
              [--start-over]   (set aside what OUT_DIR holds, under another name beside it, and begin anew)
              [--dry-run]   (lists the steps a run in OUT_DIR would take now, from the results of an earlier run there)

Without --pages the whole PDF is handled: pages without music are skipped and the pieces or movements are found from
the page layout (pipeline/segment.py, rules only); each one is then processed into OUT_DIR/NN-title/ and
OUT_DIR/pieces.md lists them. An answer belongs to one piece: where the PDF holds several, --answer is taken only by
the run of a piece (its folder and its --pages), and the run of the whole PDF stops and says so. With --pages exactly
those pages are processed as one piece into OUT_DIR.
Nothing has to be supplied by hand: voices are found and named from the score, note names are printed for every
voice (one PDF each), the soundfont is searched in the usual places, homr is taken from PATH or CSA_HOMR.
A folder belongs to one score: where OUT_DIR holds the results of a PDF with other content than SCORE.pdf, the run
stops and names both (the content is compared, not the name or the time).

Steps (a step of the table run.IO is skipped when what it reads, its command and what it wrote are as when it last
ran there, kept in work/steps.json; the engines and render.py also keep the pages they did; so an interrupted run
can be started again, and a second run only does what changed; a folder of an older version without
work/steps.json takes what it holds as the start, even engine readings older than the page images: to be sure, delete
work/omr there or run anew):
  1 render the pages                      pipeline/render.py
  2 find the staves in the image          pipeline/staves.py
  3 read the pages with Audiveris         pipeline/omr.py run --engine audiveris
  4 read the pages with homr              pipeline/omr.py run --engine homr
  5 fuse the two readings by rule         pipeline/fuse.py
  5c read the systems with notes past the  pipeline/reread.py        (homr once more, on the system alone; then 5 again)
     end of a bar once more
  6 find and name the voices              pipeline/voices.py        (tesseract)
  5b one-line percussion staves           pipeline/percussion.py    (when each stroke falls; "continue until m. N")
  6b questions about voices, instruments  pipeline/questions.py     (out/questions.md is shown and the run waits;
                                                                     --answer "..." in your own words (local model) or
                                                                     answers.json, then --go)
  7 confirm homr's grace notes           pipeline/grace_check.py     (local vision model, Ollama; not asked with --no-model
                                                                     or when the server does not answer)
  8 write MIDI and mp3                    pipeline/export.py        (fluidsynth, ffmpeg)
  8b list the bars without good evidence pipeline/review.py        (out/review: review.html, review.json, images)
  9 read the words under the voices       pipeline/lyrics.py        (tesseract; OCR draft)
 10 lyric guide                           pipeline/guide.py         (local model: text, romanisation, translation
                                                                     and notes; a draft, with the OCR text to check it)
 10b romanisation under lyrics that are    pipeline/roman.py         (with --romanise, or a dictionary: CSA_TWBLG, CSA_HAKKA; one syllable under each character
     not in Latin letters                                            where the characters are found in the image)
 11 print note names on the pages         pipeline/annotate.py      (one PDF per voice, the guide at the end)
OUT_DIR gets job.json, work/ (intermediate data), out/midi, out/audio and out/report.md.
"""
import argparse, collections, itertools, json, os, shlex, shutil, subprocess, sys, urllib.request
from fractions import Fraction
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import answer_form, as_read, bar_counts, breves, fermata, heard, leave_out, places, playing_order, questions, rules, system_cuts  # noqa: E402


WAITING = 3      # exit code: the reading is shown, the run waits for the user
NO_AUDIO = 4     # exit code (export.NO_AUDIO, and the run's): all is written but the audio asked for (out/report.md says why)
NO_TEXT = 5      # exit code: all is written, but tesseract lacks the language pack of --lang: no text was read (ocr.py)
NO_AUDIO_NO_TEXT = 6
HAN_WORDS = 'Words such as "2nd time only" are asked about in Chinese and Japanese too, but such words are read only where --lang has the language they are printed in (for example --lang eng+chi_tra, --lang eng+jpn).'
OCR_KEYS = ('fuse', 'percussion', 'voices')      # the steps of the table that read text with tesseract in --lang


def partial(no_audio, no_text):
    """the exit code of a run that wrote everything but its audio, its text, or both; 0 for a whole run"""
    return NO_AUDIO_NO_TEXT if no_audio and no_text else NO_AUDIO if no_audio else NO_TEXT if no_text else 0


def text_said(lang):
    """the text tesseract reads in lang, in words: read, or which language pack it lacks and what is lost"""
    import ocr
    miss = ocr.lacking(lang)
    if not miss:
        return None
    return (f'not read: tesseract has no language pack {", ".join(miss)} (installed: {", ".join(ocr.installed()) or "none"}); '
            'voice names, tempo marks, percussion staff names, piece titles and the lyrics of pages without a text layer '
            'were not read')
# tesseract starts one thread per core for every small crop and the threads then wait on each other: on a machine
# with few cores, or with two runs side by side, a step of seconds took minutes. One thread per call is never slower.
os.environ.setdefault('OMP_THREAD_LIMIT', '1')


# --dry-run: the steps are listed with their commands and not run (nothing is written either). The choices between
# steps are made from what the output folder already holds (an earlier run), as a real run would make them there,
# so it needs one. DRY is then a function called with each step instead of running it: DRY(name, cmd, env, ok_codes)
# -> the exit code the step is taken to give (tests give one that plays a step's part and gives other codes).
DRY = None


def dry_print(name, cmd, env=None, ok_codes=(0,)):
    extra = {k: v for k, v in (env or {}).items() if os.environ.get(k) != v}
    print(f'== {name}: ' + ' '.join(cmd) + (f'  (env {extra})' if extra else ''), flush=True)
    return 0


# The steps whose result follows from their input alone: what each reads and writes (paths in the output folder; a
# folder stands for every file in it). Such a step is skipped when its command, its input and its output are what
# they were when it last ran there (work/steps.json): nothing it reads has changed, and nobody has changed what it
# wrote (grace_check.py writes its changes to work/adopted.json, never into fuse.py's fused.json). An engine whose input changed
# since it last ran is run with --force, as it keeps the pages it read before otherwise; one whose output alone
# changed is not run (see step). Not in the table, and run
# every time as before: the steps that ask the local model (they keep their own answers), the lyrics, the note names.
# Not listed: work/ocr, the cache of text read from the page images (fuse.py and voices.py read and write it); it
# follows from the page images, which are listed, and tells by their time whether an entry is still good.
# A third item names the environment variables whose value changes the result (which homr reads; where tesseract
# finds its language files); the switches of the rules count for every step whose code uses the rules (step). An engine's version
# counts too (engine_now): a record without one is of an unknown version, which is another one. ARGS_AS_SUCH:
# arguments that do not change the result (how many pages are read at once).
IO = {
    'render': (['score.pdf', 'job.json'], ['work/page_info.json', 'work/pages']),
    'staves': (['work/pages', 'work/page_info.json', 'job.json'], ['work/staves.json', 'work/rect']),
    'audiveris': (['work/pages', 'work/staves.json', 'work/page_info.json', 'job.json'], ['work/omr/audiveris']),
    'audiveris-rect': (['work/rect', 'work/page_info.json', 'job.json'], ['work/omr/audiveris-rect']),
    'audiveris-heads': (['work/pages', 'work/rect', 'work/page_info.json', 'job.json'], ['work/omr/audiveris-heads']),
    'homr': (['work/pages', 'work/page_info.json', 'job.json'], ['work/omr/homr'], ('CSA_HOMR',)),
    'homr-again': (['work/fused.json', 'work/pages', 'job.json'], ['work/omr/homr-again'], ('CSA_HOMR',)),
    'fuse': (['work/omr', 'work/staves.json', 'work/page_info.json', 'work/pages', 'work/rect', 'answers.json', 'job.json'],
             ['work/fused.json', 'work/decisions.json', 'work/systems.json'], ('CSA_TESSDATA',)),
    'percussion': (['work/fused.json', 'work/omr', 'work/pages', 'work/rect', 'answers.json', 'job.json'], ['work/percussion.json'], ('CSA_TESSDATA',)),
    'voices': (['work/fused.json', 'work/omr', 'work/pages', 'work/rect', 'work/page_info.json', 'answers.json', 'job.json'],
               ['work/voices.json'], ('CSA_TESSDATA',)),
    'questions': (['work/fused.json', 'work/voices.json', 'work/percussion.json', 'work/pages', 'work/rect', 'answers.json', 'job.json'],
                  ['work/questions.json', 'out/questions.md', 'out/questions']),
    'export': (['work/fused.json', 'work/adopted.json', 'work/voices.json', 'work/percussion.json', 'answers.json', 'job.json'],
               ['out/export_report.json', 'out/midi', 'out/audio', 'out/score.musicxml']),
    'review': (['work/fused.json', 'work/adopted.json', 'work/voices.json', 'work/pages', 'work/rect', 'answers.json', 'job.json'],
               ['out/review']),
}
ARGS_AS_SUCH = ('--jobs',)
FORCE = ('audiveris', 'audiveris-rect', 'audiveris-heads', 'homr')
RECORD = True       # keep work/steps.json (the tests of the step lists turn it off); main reads it, never sets it
OUT = None          # set anew by every main(): the output folder of the piece (None for a whole PDF)
KEEP = True         # set anew by every main(): RECORD, and not --dry-run


_SEEN = {}          # (file, size, time written) -> sha256 of its content: a file is read once per run while unchanged;
                    # emptied by every main()


def file_digest(f):
    import hashlib
    st = os.stat(f)
    key = (f, st.st_size, st.st_mtime_ns)
    if key not in _SEEN:
        h = hashlib.sha256()
        with open(f, 'rb') as fh:
            for b in iter(lambda: fh.read(1 << 20), b''):
                h.update(b)
        _SEEN[key] = h.hexdigest()
    return _SEEN[key]


def under(top):
    """the files under a folder of the output, without the .log files: those are records of how a program ran
    (omr.py's run.log, Audiveris's own log), never read by any step, and differ from run to run"""
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(top) for f in fs if not f.endswith('.log'))


def digest(paths):
    """sha256 over the files under these paths of the output folder, names and contents; a missing one counts too"""
    import hashlib
    h = hashlib.sha256()
    for rel in paths:
        top = os.path.join(OUT, rel)
        files = under(top) if os.path.isdir(top) else [top] if os.path.exists(top) else []
        h.update(f'{rel}:{len(files)}\n'.encode())
        for f in files:
            h.update(os.path.relpath(f, OUT).encode() + b'\0' + file_digest(f).encode())
    return h.hexdigest()


def said(cmd, env, names=()):
    """the command without the arguments that do not change the result, and the variables named of its environment"""
    keep = [x for k, x in enumerate(cmd) if x not in ARGS_AS_SUCH and (k == 0 or cmd[k - 1] not in ARGS_AS_SUCH)]
    return json.dumps([keep, [[n, (env or os.environ).get(n)] for n in names]])


CODE_DIR = HERE
_CODE = {}          # script -> sha256 of the code it runs; emptied by every main()
# pipeline scripts a module starts as a program of its own (its imports do not show them); a test keeps this list
# whole: a module that starts another must be named here
LAUNCHES = {'lyrics': ['lyrics_detect']}
_IMPORTS = {}       # content of a module -> the names it imports: depends on the content alone, so it is kept


def imports_of(text):
    import ast
    if text not in _IMPORTS:
        names = []
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.Import):
                names += [x.name.split('.')[0] for x in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                names.append(n.module.split('.')[0])
        _IMPORTS[text] = names
    return _IMPORTS[text]


def code_of(script):
    """the pipeline modules a script runs: itself, what it imports from the pipeline (also inside functions), what
    it starts (LAUNCHES), and so on"""
    have = {f[:-3] for f in os.listdir(CODE_DIR) if f.endswith('.py')}
    seen, todo = set(), [script]
    while todo:
        m = todo.pop()
        if m in seen or m not in have:
            continue
        seen.add(m)
        todo += imports_of(open(os.path.join(CODE_DIR, m + '.py'), 'rb').read()) + LAUNCHES.get(m, [])
    return sorted(seen)


def code_digest(cmd):
    """sha256 over the pipeline modules the step's script runs (code_of): a step that ran with other code runs again;
    a change elsewhere in the pipeline does not touch it"""
    import hashlib
    script = os.path.basename(cmd[1])[:-3] if len(cmd) > 1 and cmd[1].endswith('.py') else None
    if script is None or not os.path.exists(os.path.join(CODE_DIR, script + '.py')):
        raise ValueError(f'a step of the table must run a pipeline script, so its code can be followed: {cmd[:2]}')
    if script not in _CODE:
        h = hashlib.sha256()
        for m in code_of(script):
            h.update(m.encode() + b'\0' + open(os.path.join(CODE_DIR, m + '.py'), 'rb').read())
        _CODE[script] = h.hexdigest()
    return _CODE[script]


def files_under(paths):
    """the files under these paths of the output folder, as names relative to it"""
    out = []
    for rel in paths:
        top = os.path.join(OUT, rel)
        out += [os.path.relpath(f, OUT) for f in under(top)] if os.path.isdir(top) else [rel] if os.path.exists(top) else []
    return out


def records():
    path = os.path.join(OUT, 'work', 'steps.json')
    return json.load(open(path)) if OUT and os.path.exists(path) else {}


def engine_now(key, env, before):
    """the version of the engine a step reads with. Where it cannot be told it is not taken for another one: it is the version
    of the last time (unknown where that has none), and the run says so"""
    import omr, tools
    v = tools.homr_number((env or os.environ).get('CSA_HOMR') or omr.find_homr()) if key.startswith('homr') else tools.audiveris_number(omr.find_audiveris())
    if v is None:
        print(f'== the version of {key} cannot be told: not compared with the one of the last run', flush=True)
        return (before or {}).get('engine') or 'unknown'
    return v


def left_out():
    return places.in_force(questions.load_answers(os.path.join(OUT, 'job.json')), os.path.join(OUT, 'work'))[1]


AHEAD = 'work/ahead'         # what answer.py put together for its reply (fuse.py --ahead), taken by the very next step or not at all


def taken_ahead(outs):
    """the files answer.py made with the answers as they are now, put where the step would write them; what the step would have said is said.
    -> whether they were there. Only main calls for it, in the step right after answer.py, with nothing in between that could change what fuse.py reads"""
    top = os.path.join(OUT, AHEAD); names = {os.path.basename(o): os.path.join(OUT, o) for o in outs}
    if not os.path.isdir(top) or not all(os.path.exists(os.path.join(top, n)) for n in (*names, 'said.txt')):
        return False
    print(open(os.path.join(top, 'said.txt')).read(), end='', flush=True)
    for n, to in names.items():
        os.replace(os.path.join(top, n), to)
    return True


def step(name, cmd, env=None, ok_codes=(0,), key=None, ahead=False):
    if key and OUT:
        ins, outs, names = (IO[key] + ((),))[:3]
        before = records().get(key)
        if 'rules' in code_of(os.path.basename(cmd[1])[:-3]):
            names = (*names, 'CSA_USE_RULES', 'CSA_SKIP_RULES')
        now = dict(code_of_the_step=code_digest(cmd), cmd=said(cmd, env, names), input=digest(ins))
        if key in FORCE or key == 'homr-again':     # (which keeps by itself what it read with the same version)
            now['engine'] = engine_now(key, env, before)
        if key in OCR_KEYS and '--lang' in cmd:
            import ocr
            miss = ocr.lacking(cmd[cmd.index('--lang') + 1])
            if miss:
                now['lacking_language_packs'] = miss
        if 'answers.json' in ins:       # an answer whose place is no longer the same is not used: which those are follows from what was shown too
            now['answers_left_out'] = left_out()
        same = bool(before) and {k: before.get(k) for k in now} == now
        # a step that read no text for want of a language pack runs again once the pack is there
        same = same and before.get('lacking_language_packs') == now.get('lacking_language_packs')
        # an engine that could not read a page (exit 1) runs again, and tries that page again
        # export without the audio it was asked for runs again: the program or sound font it lacked may be there now
        if same and before.get('output') == digest(outs) and (key not in FORCE or before['code'] == 0) \
                and not (key == 'export' and before['code'] == NO_AUDIO):
            print(f'== {name}: unchanged since it last ran, skipped', flush=True)
            return before['code']
        # An engine's reading may be put there from elsewhere (read on another machine): an engine whose code,
        # command and input are as before, that read every page the last time (exit 0) and whose files are all still
        # there is not run again however their content changed; what reads it runs again. Where files are missing
        # or a page could not be read, it runs as usual and reads only what it lacks.
        if same and key in FORCE and before['code'] == 0 and set(before.get('files', [])) <= set(files_under(outs)) \
                and all(os.path.isdir(os.path.join(OUT, o)) for o in outs):
            print(f'== {name}: unchanged since it last ran (its reading was replaced), skipped', flush=True)
            return before['code']
        if before and key in FORCE and not same:
            cmd = cmd + ['--force']         # its code, command or input changed: the pages it read are read again
    if DRY:
        code = DRY(name, cmd, env, ok_codes)
    else:
        print(f'== {name}', flush=True)
        code = 0 if ahead and taken_ahead(IO[key][1]) else subprocess.run(cmd, env=env).returncode
    if code not in ok_codes:
        sys.exit(f'step failed ({code}): {name}')
    if key and OUT and KEEP:
        rec = records()
        if 'answers_left_out' in now:   # as the step itself has seen it: fuse.py finds the systems anew
            now['answers_left_out'] = left_out()
        rec[key] = dict(now, output=digest(outs), code=code, **({'files': files_under(outs)} if key in FORCE else {}))
        dump_atomic(rec, os.path.join(OUT, 'work', 'steps.json'), indent=1)
    return code


def pdfs_of(out):
    """the PDFs an output folder holds the results of: the copy an earlier run made there, as a piece and as a whole
    PDF, and the one its job.json names"""
    found = []
    for d in (out, os.path.join(out, '_scan')):
        job = os.path.join(d, 'job.json')
        names = ['score.pdf'] + ([json.load(open(job)).get('pdf')] if os.path.exists(job) else [])
        found += [os.path.join(d, n) for n in names if n and os.path.exists(os.path.join(d, n))]
    return list(dict.fromkeys(found))


def pdf_said(path):
    """what tells one PDF from another, for the user: the file, its pages, its size and the start of its sha256"""
    try:
        from pypdf import PdfReader
        pages = f'{len(PdfReader(path).pages)} pages'
    except Exception:       # this only names the file: one that cannot be read is told by the step that reads it
        pages = 'pages not readable'
    return f'{path} ({pages}, {os.path.getsize(path)} bytes, sha256 {file_digest(path)[:12]})'


def one_score(pdf, out):
    """stops the run where the output folder holds the results of another PDF than the one given: every step reads the
    copy in the folder, so the run would give the other score's results"""
    held = pdfs_of(out)
    if held and not os.path.exists(pdf):
        sys.exit(f'PDF not found: {pdf}\nThe folder {out} holds the results of {pdf_said(held[0])}. To go on with that score, give that file.')
    other = [h for h in held if file_digest(h) != file_digest(pdf)]
    if other:
        sys.exit(f'Nothing was run: the folder {out} holds the results of another PDF.\n'
                 f'  in the folder: {pdf_said(other[0])}\n  given now:     {pdf_said(pdf)}\n'
                 'Give another folder for this score, or add --start-over: what the folder holds is then set aside under '
                 'another name beside it, not deleted, and the run begins anew.')


def set_aside(pdf, out):
    """--start-over: the output folder is renamed to NAME-earlier-1 (-2, ...), whole, so the run finds none"""
    if not os.path.exists(pdf):
        sys.exit(f'PDF not found: {pdf}')
    top = os.path.realpath(out)
    if not os.path.isdir(top) or not os.listdir(top):
        return
    if not pdfs_of(top):
        sys.exit(f'--start-over sets aside the results of an earlier run, and {out} holds none (no score.pdf of a run). Nothing was moved.')
    if os.path.commonpath([top, os.path.realpath(pdf)]) == top:
        sys.exit(f'--start-over sets the folder {out} aside, and the PDF given is in it: {pdf}. Copy it out of the folder first.')
    n = next(k for k in itertools.count(1) if not os.path.lexists(f'{top}-earlier-{k}'))
    os.rename(top, f'{top}-earlier-{n}')
    print(f'== set aside: what {out} held is now in {top}-earlier-{n}. Leave --start-over out of the next command, or this run is set aside too.', flush=True)


def copy_in(pdf, to):
    """the PDF's copy in the output folder, whole or not there: a run broken off while copying leaves no part of it"""
    shutil.copy(pdf, to + '.part')
    os.replace(to + '.part', to)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pdf'); ap.add_argument('out'); ap.add_argument('--pages', default='')
    ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--no-model', action='store_true')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--tempo', type=float)
    ap.add_argument('--homr'); ap.add_argument('--lang', default='eng'); ap.add_argument('--program', default='0')
    ap.add_argument('--programs', help='timbre of single voices: T2=cello,S=52 (see export.py)')
    ap.add_argument('--jobs', type=int, default=2); ap.add_argument('--soundfont')
    ap.add_argument('--romanise', action='store_true'); ap.add_argument('--go', action='store_true')
    ap.add_argument('--answer', help='your answer to the reading and its questions, in your own words')
    ap.add_argument('--unpitched', help='voices whose notes have no pitch (cross noteheads): T2,B2:1-8 (see export.py)')
    ap.add_argument('--names', choices=['letter', 'fixed', 'movable', 'jianpu', 'none'])
    ap.add_argument('--dry-run', action='store_true', help='list the steps and their commands without running them')
    ap.add_argument('--start-over', action='store_true', help='set aside what OUT_DIR holds, under another name beside it, and begin anew')
    a = ap.parse_args()
    global DRY, OUT, KEEP
    OUT, KEEP = None, RECORD and not a.dry_run
    _SEEN.clear()
    _CODE.clear()
    if a.start_over and a.dry_run:
        sys.exit('--dry-run lists the steps from the results of an earlier run, and --start-over sets them aside: give one of the two')
    if a.start_over:
        set_aside(a.pdf, a.out)
    one_score(a.pdf, a.out)
    if a.dry_run and not DRY:
        DRY = dry_print
        need = os.path.join(a.out, 'work', 'fused.json') if a.pages else os.path.join(a.out, '_scan', 'work', 'pieces.json')
        if not os.path.exists(need):
            sys.exit(f'--dry-run lists the steps from the results of an earlier run in {a.out}, and there are none ({need})')
    if not DRY:
        os.makedirs(a.out, exist_ok=True)
    if not a.pages:
        return whole(a)
    OUT = a.out
    if not a.dry_run:
        # the external programs and models this run uses, at the head of its record (run.log is read by no step).
        # a.out was made above; each run of the same folder adds its own block, so the record keeps every run's.
        # A --dry-run runs nothing and writes none
        import time, tools
        from grace_check import GRACE_MODEL
        with open(os.path.join(a.out, 'run.log'), 'a') as log:
            log.write(f'== run.py {time.strftime("%Y-%m-%d %H:%M:%S")} pages {a.pages}\n'
                      + tools.block(None if a.no_model else a.model, None if a.no_model else GRACE_MODEL, a.homr, a.soundfont))
    pdf = os.path.join(a.out, 'score.pdf')
    if not os.path.exists(pdf) and not DRY:
        copy_in(a.pdf, pdf)
    job = os.path.join(a.out, 'job.json')
    if not os.path.exists(job) and not DRY:
        dump_atomic(dict(pdf='score.pdf', source=dict(kind='pdf'), work='work', pages=a.pages, dpi='omr'), job)
    py = sys.executable
    env = dict(os.environ)
    homr = a.homr or shutil.which('homr') or os.environ.get('CSA_HOMR')
    if homr:
        env['CSA_HOMR'] = homr
    pg = ['--pages', a.pages] if a.pages else []
    step('1 render', [py, os.path.join(HERE, 'render.py'), job] + pg, key='render')
    step('2 staves', [py, os.path.join(HERE, 'staves.py'), job, '--no-overview'] + pg, key='staves')
    apath = os.path.join(a.out, 'answers.json')

    def options():      # kinds of notation Audiveris reads only when told to: answers.json "reading_options"
        return sorted(questions.load_answers(job).get('reading_options') or [])

    def settings():     # what the user set in their answer: answers.json "settings" (questions.py SETTINGS)
        return questions.load_answers(job).get('settings') or {}

    def over_long():
        # Notes that end after the end of their bar: homr reads that system once more, alone, and fuse.py takes from that reading the lengths in
        # that bar where they fill it (reread.py).
        import reread, rules
        if not rules.on('read-again') or not reread.wanted(BAR.rules(os.path.join(a.out, 'work'))['systems']):
            return
        step('5c homr on the systems with notes past the end of a bar', [py, os.path.join(HERE, 'reread.py'), job], env, key='homr-again')
        step('5 fuse once more', [py, os.path.join(HERE, 'fuse.py'), job, '--lang', a.lang] + pg, key='fuse')

    def read():
        sw = ['--switches', ','.join(options())]
        # a page an engine cannot read is reported by exit code 1; the other engine still covers it.
        step('3 audiveris', [py, os.path.join(HERE, 'omr.py'), 'run', job, '--engine', 'audiveris', '--jobs', str(a.jobs)] + sw + pg,
             env, ok_codes=(0, 1), key='audiveris')
        # Bent pages (photo, book scan: staves.py wrote work/rect/p-NNN.png for them) are read by Audiveris a second
        # time straightened; fuse.py takes, bar by bar, the reading that homr or a rule confirms. homr straightens
        # pages itself and reads only the page as it is.
        if any(f.endswith('.png') for f in os.listdir(os.path.join(a.out, 'work', 'rect'))) if os.path.isdir(os.path.join(a.out, 'work', 'rect')) else False:
            step('3b audiveris on the straightened pages', [py, os.path.join(HERE, 'omr.py'), 'run', job, '--engine', 'audiveris',
                 '--source', 'rect', '--jobs', str(a.jobs)] + sw + pg, env, ok_codes=(0, 1), key='audiveris-rect')
        step('4 homr', [py, os.path.join(HERE, 'omr.py'), 'run', job, '--engine', 'homr', '--jobs', '1'] + pg, env, ok_codes=(0, 1), key='homr')
        step('5 fuse', [py, os.path.join(HERE, 'fuse.py'), job, '--lang', a.lang] + pg, key='fuse')
        # Noteheads drawn as crosses (spoken rhythm, claps, percussion on a five-line staff): fuse.py sees them in
        # the image. Audiveris reads the rhythm of such bars far better when told to look for crosses, but that
        # changes a few bars of ordinary pages, so only the pages that have them are read once more that way and
        # fuse.py takes from that reading the bars of crosses and whatever else homr or a rule confirms.
        fused = BAR.rules(os.path.join(a.out, 'work'))
        crosses = sorted({s['page'] for s in fused['systems'] for st in s['staves'] for b in st['bars'] if b.get('unpitched')})
        if crosses and 'crossHeads' not in options():
            step('5a audiveris looking for cross noteheads', [py, os.path.join(HERE, 'omr.py'), 'run', job, '--engine', 'audiveris',
                 '--tag', 'heads', '--jobs', str(a.jobs), '--switches', ','.join(options() + ['crossHeads']),
                 '--pages', ','.join(map(str, crosses))], env, ok_codes=(0, 1), key='audiveris-heads')
            step('5 fuse again', [py, os.path.join(HERE, 'fuse.py'), job, '--lang', a.lang] + pg, key='fuse')
        over_long()
        step('5b percussion staves', [py, os.path.join(HERE, 'percussion.py'), job, '--lang', a.lang], key='percussion')
        step('6 voices', [py, os.path.join(HERE, 'voices.py'), job, '--lang', a.lang], key='voices')

    read()
    # The reading of the score (voices, layouts, what is not settled) is shown and the run waits: scores have many
    # exceptions, so the user confirms or corrects in answers.json before the long steps. --go, or "confirmed": true
    # in answers.json, lets the run pass: "confirmed" only while the reading is the one that was confirmed (kept.py).
    if a.answer:        # the user's answer in their own words: the local model turns it into answers.json and says what it understood
        before = options(); ahead = os.path.join(OUT, AHEAD)
        if not DRY:
            shutil.rmtree(ahead, ignore_errors=True)          # of a run that was broken off
        step('6a answer', [py, os.path.join(HERE, 'answer.py'), job, a.answer, '--model', a.model, '--host', a.host, '--ahead', ahead, '--lang', a.lang] + pg)
        if options() != before:     # the answer names notation that was not looked for: the pages are read again
            read()
        else:                       # the lines of music follow the staves as the user names them (corrections.name_lines)
            step('5 fuse (with the answer)', [py, os.path.join(HERE, 'fuse.py'), job, '--lang', a.lang] + pg, key='fuse', ahead=True)
            over_long()
            step('5b percussion staves', [py, os.path.join(HERE, 'percussion.py'), job, '--lang', a.lang], key='percussion')
            step('6 voices (with the answer)', [py, os.path.join(HERE, 'voices.py'), job, '--lang', a.lang], key='voices')
        if not DRY:
            shutil.rmtree(ahead, ignore_errors=True)          # not taken (the pages were read again): it is of no use any more
    ask = [py, os.path.join(HERE, 'questions.py'), job, '--out', os.path.join(a.out, 'out')]
    step('6b questions', ask, ok_codes=(0, 3), key='questions')
    import kept
    answers, unread = questions.read_answers(job)
    # what was confirmed, and whether it is still what is there (kept.py). A dry run looks and keeps nothing
    on, told = kept.check(a.out, a.pages, answers, a.go, bool(a.answer), keep=KEEP, unread=unread, unpitched=a.unpitched)
    if not on:
        if answers.get('confirmed'):    # the questions that a confirmed reading no longer lists are shown again
            step('6b questions', ask + ['--not-confirmed'], ok_codes=(0, 3))
        if DRY:
            DRY('waits for the user', [], None, ())
            sys.exit(WAITING)
        print(open(os.path.join(a.out, 'out', 'questions.md')).read())
        print('\n'.join(told))
        print(f'Waiting for you: check the reading above ({os.path.join(a.out, "out", "questions.md")}, with pictures). '
              f'Answer in your own words with --answer "..." (or edit {apath}), then run the same command with --go.')
        if made_before(a.out):
            print(made_before(a.out))
        sys.exit(WAITING)
    if told:          # nothing to wait for, but it is not said again
        print('\n'.join(told))
    used_model = False
    if not a.no_model:
        try:
            urllib.request.urlopen(a.host.rstrip('/') + '/api/tags', timeout=5).read()
            step('7 grace check', [py, os.path.join(HERE, 'grace_check.py'), job, '--host', a.host])
            used_model = True
        except Exception as e:
            print(f'== 7 grace check: the model is not asked, no Ollama server at {a.host} ({type(e).__name__})')
    if not used_model:      # adopted.json is written anew all the same: which earlier answers still hold, and what nobody confirmed
        step('7 grace notes without the model', [py, os.path.join(HERE, 'grace_check.py'), job, '--without', 'no-model' if a.no_model else 'unreachable'])
    ex = [py, os.path.join(HERE, 'export.py'), job, '--out', os.path.join(a.out, 'out'), '--program', str(a.program)]
    tempo = a.tempo or settings().get('tempo')
    if tempo:
        ex += ['--tempo', str(tempo)]
    if a.soundfont:
        ex += ['--soundfont', a.soundfont]
    if a.unpitched:
        ex += ['--unpitched', a.unpitched]
    if a.programs:
        ex += ['--programs', a.programs]
    if not DRY:         # until the report is written anew: the files are not those the last one tells of, however this run ends
        report_not_yet(a.out)
    exported = step('8 export', ex, ok_codes=(0, NO_AUDIO), key='export')
    step('8b list the bars that need review', [py, os.path.join(HERE, 'review.py'), a.out], key='review')
    # the words: read under every voice staff (OCR draft), then the guide (text, romanisation, translation, notes)
    # by the local model; neither may stop the run, the music is already written
    step('9 lyrics', [py, os.path.join(HERE, 'lyrics.py'), job, '--lang', a.lang], ok_codes=range(256))
    if used_model or os.path.exists(os.path.join(a.out, 'work', 'lyrics.json')):
        step('10 lyric guide', [py, os.path.join(HERE, 'guide.py'), job, '--model', a.model, '--host', a.host]
             + ([] if used_model else ['--no-model']), ok_codes=range(256))
    # the local model alone was wrong for most Taiwanese characters when measured: on by request, or with the dictionary
    sets = settings()
    want = sets.get('romanise', 'auto')
    if (a.romanise or want == 'on' or os.environ.get('CSA_TWBLG') or os.environ.get('CSA_HAKKA')) and want != 'off' and os.path.exists(os.path.join(a.out, 'work', 'guide_read.json')):
        step('10b romanisation under the lyrics', [py, os.path.join(HERE, 'roman.py'), job, '--model', a.model, '--host', a.host],
             ok_codes=range(256))
    names = a.names or sets.get('note_names') or 'letter'      # the command line, then the user's answer
    if names != 'none':
        voices = json.load(open(os.path.join(a.out, 'work', 'voices.json')))['voices']
        print('== 11 note names', flush=True)
        for v in voices:
            cmd = [py, os.path.join(HERE, 'annotate.py'), job, '--voices', v, '--style', names]
            code = DRY(f'11 note names {v}', cmd, None, range(256)) if DRY else subprocess.run(cmd).returncode
            if code:
                print(f'note names for {v} failed ({code})')
    if DRY:
        DRY('report', [], None, ())
        return
    finish(a.out, exported, text_said(a.lang))


GRACE_WHY = {'no-model': 'this run was made with --no-model',
             'unreachable': 'Ollama is not running, does not have the model, or stopped answering',
             'stale': 'the answers there are of another reading of the score', 'not run': 'the grace check has not run'}


def grace_said(x):
    """export's grace_notes_unconfirmed in words: a section of the report, nothing where every place has an answer"""
    if not x:
        return []
    at = x['places']; stay = sum(p['stands'] for p in at)
    from grace_check import GRACE_MODEL
    L = ['', '## Grace notes nobody confirmed', '',
         f'- No local model was used for these ({GRACE_WHY[x["why"]]}): at {len(at)} places of the sung staves homr read a grace note '
         f'that is not confirmed. {len(at) - stay} are left out of the audio for that reason; {stay} are played, as both engines read one.',
         f'- To have them confirmed: install Ollama and the model ({GRACE_MODEL}), then run the same command again'
         f'{" without --no-model" if x["why"] == "no-model" else ""}. The model looks at each place, and a grace note it sees is played.']
    return L + [f'- bar {p["bar"]} (page {p["page"]}, system {p["system"]}, staff {p["staff"]}): {"played" if p["stands"] else "left out"}' for p in at]


def order_stopped(x):
    """export's playing_order "stopped_at", in words: for the report and its questions"""
    return (f'the playing order was not worked out to its end: it goes round in a circle and was stopped at bar {x["bar"]} (page {x["page"]}). '
            'The files hold the bars up to there, the circle several times over. Say in your answer in which order the bars are played, '
            'or take back what you said about it ("after bar N no jump", "repeat A-B x2")')


def made_before(out):
    """at a stop: that the music files in out/ are of an earlier run, where there are any; None on a first run"""
    d = os.path.join(out, 'out', 'midi')
    if os.path.isdir(d) and any(f.endswith('.mid') for f in os.listdir(d)):
        return f'The music files and report.md in {os.path.join(out, "out")} are of an earlier run: an answer given since then is not in them. The run with --go makes them anew.'


def report_not_yet(out, why=None):
    """in the place of the report while there is none of these files. why: what stopped it"""
    os.makedirs(os.path.join(out, 'out'), exist_ok=True)
    with open(os.path.join(out, 'out', 'report.md'), 'w') as f:
        f.write('# Run report\n\n## THIS REPORT IS NOT WRITTEN\n\n' + (f'The report could not be written ({why}).' if why else 'The run did not come to its end, or is still going on.')
                + ' The files in this folder may be newer than the last report, and what is to be checked in them is not listed here. Run the same command again (without --answer: the answers are kept).\n')


def finish(out, exported, text=None):
    """the report, the lines of the audio and the text in run.log, and the exit code where export made no audio it was
    asked for (NO_AUDIO), tesseract read no text (text: what it lacks; NO_TEXT), or both"""
    try:
        audio = report(out, text)
    except Exception as e:
        report_not_yet(out, f'{type(e).__name__}: {e}')
        print('THE REPORT WAS NOT WRITTEN: the files are made, but out/report.md does not tell of them', file=sys.stderr)
        raise
    with open(os.path.join(out, 'run.log'), 'a') as log:
        log.write(f'audio: {audio}\n' + f'text: {text or "read"}\n')
    if exported == NO_AUDIO:
        print(f'AUDIO NOT MADE: {audio}', file=sys.stderr)
    if text:
        print(f'TEXT NOT READ: {text}', file=sys.stderr)
    code = partial(exported == NO_AUDIO, bool(text))
    if code:
        sys.exit(code)


def of_piece(a, pc):
    """the arguments of the run of one piece of a whole PDF: its folder, its pages and the options of this run"""
    args = [a.pdf, os.path.join(a.out, pc['slug']), '--pages', f'{pc["first"]}-{pc["last"]}', '--model', a.model,
            '--host', a.host, '--lang', a.lang, '--program', str(a.program), '--jobs', str(a.jobs)] + (['--names', a.names] if a.names else [])
    if a.romanise:
        args.append('--romanise')
    if a.go:
        args.append('--go')
    for flag, val in (('--tempo', a.tempo), ('--homr', a.homr), ('--soundfont', a.soundfont), ('--unpitched', a.unpitched), ('--programs', a.programs)):
        if val:
            args += [flag, str(val)]
    if a.no_model:
        args.append('--no-model')
    return args


def whole(a):
    """the whole PDF: find the pieces by rule, then one run per piece"""
    py = sys.executable
    scan = os.path.join(a.out, '_scan')
    pdf = os.path.join(scan, 'score.pdf')
    job = os.path.join(scan, 'job.json')
    if not DRY:
        os.makedirs(scan, exist_ok=True)
    if not os.path.exists(pdf) and not DRY:
        copy_in(a.pdf, pdf)
    if not os.path.exists(job) and not DRY:
        dump_atomic(dict(pdf='score.pdf', source=dict(kind='pdf'), work='work', pages='', dpi=150), job)
    step('0a render every page (150 dpi)', [py, os.path.join(HERE, 'render.py'), job])
    step('0b staves on every page', [py, os.path.join(HERE, 'staves.py'), job, '--no-overview'])
    step('0c find the pieces', [py, os.path.join(HERE, 'segment.py'), job, '--lang', a.lang])
    seg = json.load(open(os.path.join(scan, 'work', 'pieces.json')))
    if not seg['pieces']:
        sys.exit('no music found in this PDF')
    if a.answer and len(seg['pieces']) > 1:     # whose answer it is, is not known: no piece hears it, so nothing runs
        sys.exit('\n'.join([f'--answer was not used and no piece was run: this PDF holds {len(seg["pieces"])} pieces and an answer belongs to '
                            'one of them. Give it to that piece, with its folder and its pages:']
                           + [f'  piece {pc["index"]}: run.py {shlex.join(of_piece(a, pc))} --answer "..."' for pc in seg['pieces']]))
    L = ['# Pieces found', '', '| # | pages | title read | folder | result |', '|---|---|---|---|---|']
    failed = no_audio = no_text = 0
    waiting = []
    for pc in seg['pieces']:
        out = os.path.join(a.out, pc['slug'])
        cmd = [py, os.path.abspath(__file__)] + of_piece(a, pc)
        if a.answer:
            cmd += ['--answer', a.answer]
        if DRY:
            rc = DRY(f'piece {pc["index"]}', cmd, None, range(256))
        else:
            print(f'#### piece {pc["index"]}: pages {pc["first"]}-{pc["last"]} -> {out}', flush=True)
            rc = subprocess.run(cmd).returncode
        waiting += [pc] if rc == WAITING else []
        failed += rc not in (0, WAITING, NO_AUDIO, NO_TEXT, NO_AUDIO_NO_TEXT)
        no_audio += rc in (NO_AUDIO, NO_AUDIO_NO_TEXT)
        no_text += rc in (NO_TEXT, NO_AUDIO_NO_TEXT)
        L.append(f'| {pc["index"]} | {pc["first"]}-{pc["last"]} | {pc["title"] or ""} | {pc["slug"]} | '
                 f'{"ok" if rc == 0 else "waiting for you: out/questions.md" if rc == WAITING else "ok, but no audio: out/report.md" if rc == NO_AUDIO else "ok, but no text read: out/report.md" if rc == NO_TEXT else "ok, but no audio and no text read: out/report.md" if rc == NO_AUDIO_NO_TEXT else "failed"} |')
    if not DRY:
        L += [''] + [f'- {n}' for n in seg['notes']]
        open(os.path.join(a.out, 'pieces.md'), 'w').write('\n'.join(L) + '\n')
        print('pieces:', os.path.join(a.out, 'pieces.md'))
    if waiting:
        print('waiting for you, the reading is in out/questions.md of each folder:')
        for pc in waiting:
            print(f'  piece {pc["index"]}: run.py {shlex.join(of_piece(a, pc))}')
        print('To correct one, run its line with --answer "..." added. When all are right, run the whole PDF again with --go.')
    # the titles of the pieces are read with tesseract too (segment.py)
    sys.exit(1 if failed else WAITING if waiting else partial(no_audio, no_text or (not DRY and bool(text_said(a.lang)))))


def read_again_said(tried):
    """the report's lines on the systems read once more for their over-long bars (reread.fill): what came of it, and those that could not be read"""
    if not tried:
        return []
    L = ['', '## Notes past the end of their bar', '', f'- {sum(x["over"] for x in tried)} bars of one staff in {len(tried)} systems held notes that end after the end of the bar. '
         f'These systems were read once more, each alone; {sum(x["filled"] for x in tried)} of the bars were filled by the lengths read then. All of them are in the list of bars to check.']
    return L + [f'- page {x["page"]} system {x["system"] + 1} could not be read again ({x["why"]}): its bars stay as they were.' for x in tried if x['why']]


def guide_missing(out):
    """the lyric guide's pages or lines that could not be drawn (guide.py), as a section of the report"""
    p = os.path.join(out, 'work', 'guide.json'); x = json.load(open(p)).get('not_drawn') if os.path.exists(p) else None
    return ['', '## Pages of the lyric guide that could not be drawn', '', 'The words themselves are all in out/lyrics_guide.md.', ''] + [f'- {t}' for t in x] if x else []


def report(out, text=None):
    answers, unread = questions.read_answers(os.path.join(out, 'job.json')); counted = places.told_of_numbers(places.counted_now(answers, os.path.join(out, 'work'))); answers, left_out = places.in_force(answers, os.path.join(out, 'work'))
    fused = playing_order.with_rests(BAR.fusion(os.path.join(out, 'work')), answers)
    left_out = {**left_out, **places.no_voice(answers, json.load(open(os.path.join(out, 'work', 'voices.json')))['voices']), **places.not_fitting(fused)}
    no = playing_order.numbers(fused['systems'])
    voices = json.load(open(os.path.join(out, 'work', 'voices.json')))
    exp = json.load(open(os.path.join(out, 'out', 'export_report.json')))
    from export import audio_said
    from readings import said_missing
    audio = audio_said(exp['audio'])
    st = collections.Counter(); unc = []
    for si, s in enumerate(fused['systems']):
        for k, x in enumerate(s['staves']):
            role = voices['systems'][si]['staves'][k]
            if role['role'] != 'voice':
                continue
            for c, b in enumerate(x['bars']):
                st[b['status']] += 1
                if b['status'] in ('prior', 'single-invalid', 'missing'):
                    unc.append((no[si][c], '+'.join(role['voices']), s['page'], b['status']))
    n = sum(st.values())
    unread = answer_form.told(unread, voices, places.found(os.path.join(out, 'work')) or {}, playing_order.slots(fused['systems']))
    at = playing_order.slots(fused['systems'])
    L = ['# Run report', ''] + (['## ENTRIES OF answers.json THAT WERE NOT USED', '', 'The program does not read them as they are written. Answer again where they still hold:', '']
                                + [f'- {x}' for x in unread.values()] + [''] + ([] if left_out else ['## The run', '']) if unread else []) + (['## ANSWERS OF YOURS THAT WERE NOT USED', '', 'The systems they were given for are not the same now. Give them again if they still hold:', '']
                                + [f'- {x}' for x in left_out.values()] + ['', '## The run', ''] if left_out else []) + [
         *(f'- {x}' for x in counted), f'- Voices: {", ".join(voices["voices"])}', f'- Bars: {exp["bars"]} written, {exp["bars_played"]} played with repeats',
         f'- Tempo: {exp["tempo"]} ({exp["tempo_source"]}); marks at bars {exp["tempo_marks"]}',
         f'- Fermatas: {exp["fermatas"]}; repeat ends at bars {[i + 1 for i in exp["repeats"]]}',
         f'- Files: {exp["midi_files"]} MIDI, {exp["audio_files"]} mp3', f'- Audio: {audio}'] + ([f'- Text: {text}'] if text else []) + ['',
         '## How each voice bar was decided', '',
         '| decision | bars | share |', '|---|---|---|']
    names = dict(agree='both engines agree', **{'rule-length': 'bar length rule', 'rule-doubling': 'doubling rule',
                 'prior': 'fixed preference (unchecked)',
                 'single': 'one engine only', 'single-invalid': 'one engine only, wrong length', 'missing': 'no reading'})
    for k, v in st.most_common():
        L.append(f'| {names.get(k, k)} | {v} | {100 * v / n:.1f}% |')
    miss = exp.get('engines_missing') or []
    if miss:
        L += ['', '## Pages an engine did not read (where it read none of them, the bars have nothing to be checked against)', '']
        L += [f'- page {m["page"]}: {said_missing(m)}' for m in miss]
        for m in miss:
            print(f'page {m["page"]}: {said_missing(m)}')
    L += read_again_said(fused.get('read_again') or []) + guide_missing(out)
    part = {p: n for p, n in (exp.get('bars_read') or {}).items() if n['both'] < n['bars']}
    if part:
        L += ['', '## Bars both engines read, by page (pages where that is not every bar; the others have nothing to be checked against)', '',
              '| page | bars | both engines | Audiveris | homr |', '|---|---|---|---|---|']
        L += [f'| {p} | {n["bars"]} | {n["both"]} ({100 * n["both"] // n["bars"]}%) | {n["Audiveris"]} | {n["homr"]} |' for p, n in part.items()]
    L += ['', '## Bars to check by ear or eye', '']
    L += [f'- bar {b} {v} (page {p}): {s}' for b, v, p, s in unc] or ['- none']
    gc = fused.get('grace_checks')
    if gc and (gc['asked'] or not gc.get('without')):
        L += ['', '## Grace notes', '', f'- homr read a grace note at {gc["asked"]} places of the sung staves; the local model ({gc["model"]}) '
              f'saw one at {gc["seen"]} and none at {gc["asked"] - gc["seen"]}. {gc["asked"] - gc["reused"]} were asked in this run; for {gc["reused"]} the answer of an earlier '
              f'run is used, as the picture and the question are the same. Those that stand are listed in review/ (reason: grace).']
    L += grace_said(exp.get('grace_notes_unconfirmed'))
    if fused.get('not_arbitrated'):
        L += ['', '## Not shown to the local model (no picture of the place could be cut from the page)', '']
        number = [n for row in no for n in row]           # grace_check.py counts the bars read
        L += [f'- bar {number[x["bar"] - 1]} (page {x["page"]}, system {x["system"]}, staff {x["staff"]}), {x["what"]}: {x["why"]}; '
              'it stays as the rules left it' for x in fused['not_arbitrated']]
    if exp.get('systems_joined_by_hand'):
        L += ['', '## Systems put together by your answer (the page was read as separate systems there)', '']
        apart = {(s['page'], s['system'] + 1): '. They were ' + system_cuts.apart(s) for s in fused['systems'] if s.get('read_apart')}
        L += [f'- page {x["page"]}, system {x["system"]}: {x["of"]} systems read as one' + apart.get((x['page'], x['system']), '') for x in exp['systems_joined_by_hand']]
    if any(s.get('cut_by_hand') for s in fused['systems']):
        L += ['', '## Systems cut in two by your answer', '', *system_cuts.reported(fused['systems'])]
    sounds = heard.kept(out)
    if sounds:
        L += ['', '## What sounds otherwise after your answers about the systems of a page', *(y for x in heard.told(sounds) for y in ([x] if x.startswith('- ') else ['', x, '']))]
    if answers.get('counts'):
        L += ['', '## Systems whose number of bars you gave', '', *bar_counts.reported(answers['counts'], fused['systems'], exp.get('bar_lengths_to_check') or ())]
    if answers.get('lengths'):
        L += ['', '## Bars whose length you gave', '', *breves.reported(answers['lengths'], at, fused['systems']), *(f'- {x[0].upper()}{x[1:]}.' for x in as_read.told(fused, voices))]
    if exp.get('notes_by_hand'):
        L += ['', '## Notes written by hand (from your answers, not read from the page)', '']
        L += [f'- bar {x["bar"]} (page {x["page"]}): {", ".join(x["voices"])}' for x in exp['notes_by_hand']]
    if exp.get('notes_by_hand_of_all'):
        L += ['', 'These answers are from before an answer about a note was kept with the voice it names. Each still changes the notes of every voice of its staff, as it did when you gave it. Where you meant one voice only, '
              'give the answer again: it takes the place of the earlier one, and changes only the voice you name.', '',
              'Before, a tie was taken away wherever its note was changed. Now it stays where the changed note still leads to a note of its pitch, for example where both of two tied notes were changed to the same one. '
              'Where no tie is printed there, say untie for the first of them.', '']
        L += [f'- bar {x["bar"]} (page {x["page"]}), beat {x["beat"]}: {" and ".join(x["voices"])}' for x in exp['notes_by_hand_of_all']]
    if exp.get('tempo_unit_unsure'):
        L += ['', '## Tempo marks whose note was not made out', '',
              'The number was read but not which note it counts (quarter, eighth, half). If another note is printed, the tempo is wrong by that much:', '']
        L += [f'- bar {t["bar"]} (page {t["page"]}): {t["printed"]}, played as {t["bpm"]:g} quarter notes a minute' for t in exp['tempo_unit_unsure']]
    if exp.get('opening_tempo_assumed'):
        L += ['', f'Opening tempo: {exp.get("tempo")} is assumed ({exp.get("tempo_source")}). If the score prints a tempo at the beginning, give it with --tempo.']
    if exp.get('tracks_share_a_channel'):
        L += ['', 'More than 15 lines: in all.mid some tracks share a MIDI channel (one timbre, and a note both hold is cut when either ends).']
    L += fermata.reported(fused['systems'], voices, answers.get('fermatas'))
    L += ['', '## Voices that hold two notes at once (every voice file should be one line)', '']
    if exp.get('two_notes_in_one_line'):
        L += ['The bar is the one in which the two sound together. Look at the bar before it too: a note read too long there sounds on into this one.', '']
    L += [f'- bar {x["bar"]} (page {x["page"]}{playing_order.nth_time(x)}): {x["voice"]}' for x in exp.get('two_notes_in_one_line') or []] or ['- none']
    if exp.get('playing_order'):
        x = exp['playing_order']
        L += ['', '## Playing order', '', f'The bars are played in this order: {x["bars"]}.' + (f' Repeats after a jump: {"; ".join(x["repeats_after_a_jump"])}.' if x['repeats_after_a_jump'] else '')]
        L += [f'- NOT FINISHED: {order_stopped(x["stopped_at"])}'] if x.get('stopped_at') else []
        L += [f'- NOT APPLIED: {n}' for n in x['not_applied']]
        L += [f'- {leave_out.named(o["first"] - 1, o["last"] - 1)}: left out as you said, of every MIDI and sound file and of the score file (score.musicxml); the other bars keep their numbers' for o in x.get('left_out') or []]
        L += [f'- {", ".join(o["voices"])}: bar{"s" * (o["last"] > o["first"])} {playing_order.spans(range(o["first"] - 1, o["last"]))} {"are" if o["last"] > o["first"] else "is"} sung only {o["times"]} they are played, in the MIDI and the sound. The score file (score.musicxml) prints them once, as the page does, and does not say so'
              for o in x.get('only') or []]
        L += [f'- page {d["page"]}: "{d["text"]}" is printed and not followed' for d in x['printed_not_followed']]
    if exp.get('first_endings_unsure'):
        L += ['', '## First endings of more bars than one bracket shows', ''] + [f'- page {x["page"]}: {x["why"]}' for x in exp['first_endings_unsure']]
    if exp.get('notes_beside_a_rest_listed'):
        L += ['', '## Notes a voice does not sing because it rests', ''] + [f'- page {x["page"]}, system {x["system"]}: {x["why"]}' for x in exp['notes_beside_a_rest_listed']]
    if exp.get('notes_in_no_line'):
        L += ['', '## Notes in the file of a voice only', '', 'These notes are in the file of the voice (MIDI and mp3) and in the mp3 of all voices (all.mp3, all_with_accompaniment.mp3), but not in the MIDI files of the same name '
              '(all.mid, all_with_accompaniment.mid) nor in the files of the lines of a divided voice (-upper, -lower, -div1 ...). Either a voice that divides has more notes at once than lines there; or, where it is marked, the note is tied to one '
              'that does not follow on: then it is missing in all.mid also for a voice that does not divide.', '']
        L += [f'- bar {x["bar"]} (page {x["page"]}, system {x["system"]}): {x["voice"]}, beat {Fraction(x["onset"]) + 1}, {x["note"]}' + (', tied to a note that does not follow on' if x.get('tied') else '')
              for x in exp['notes_in_no_line']]
    if exp.get('notes_between_listed'):
        L += ['', '## Notes between two voices of one staff', ''] + [f'- page {x["page"]}, system {x["system"]}: {x["why"]}' for x in exp['notes_between_listed']]
    if exp.get('rests_missing'):
        L += ['', '## Bars of rest that are missing', '',
              'A thick line with a number stands for several bars of rest. How many was not said, so they are not in the files and everything behind them comes too early:', '']
        L += [f'- page {x["page"]}, system {x["system"]}: ' + (f'{x["signs"]} signs' if x['signs'] > 1 else 'a sign')
              + (f' read as bar {x["bar"]}' if x['side'] == 'is' else f' {x["side"]} bar {x["bar"]}') for x in exp['rests_missing']]
    if exp.get('rests_put_in'):
        L += ['', '## Bars of rest put in by your answer', '', 'No voice, piano or percussion sounds in them. Each is as long as the time signature before it says:', '']
        L += [f'- bars {x["first"]}-{x["last"]} (page {x["page"]}): {x["bars"]} bars of {x["length"]} quarter notes' + (f'; the bar after them is in {x["then"]}: if that began before the rest, its length is wrong' if x['then'] else '')
              for x in exp['rests_put_in']]
    L += ['', '## Bar lengths to check (one wrong length shifts every bar after it)', '']
    if exp.get('bar_lengths_to_check'):
        L += [f'Where the page shows another length, say it: "bar N is 3 beats long". {breves.BEAT} It holds for all staves of the bar.', '']
    L += [f'- bar {x["bar"]} (page {x["page"]}): {x["why"]}' for x in exp.get('bar_lengths_to_check') or []] or ['- none']
    qpath = os.path.join(out, 'work', 'questions.json')
    qs = json.load(open(qpath)) if os.path.exists(qpath) else []; look = [q for q in qs if rules.informs(q)]; qs = [q for q in qs if q not in look]
    # known only now, after questions.md was written
    late = [f'- page {x["page"]}: {order_stopped(x)}' for x in [(exp.get('playing_order') or {}).get('stopped_at')] if x]
    L += ['', *questions.look_at(look)[:-1]] if look else []
    L += ['', '## Questions (out/questions.md shows each with its system)', '', HAN_WORDS, ''] + late + [f'- page {q["page"]}: {q["note"]}' for q in qs] or ['- none']
    blanks = questions.blanks_said(answers, voices) + [f'{x}. This was so before your answer too' for x in questions.clashes(answers, voices, stood=True)]
    L += ['', '## Staves you did not name', ''] + [f'- {x}' for x in blanks] if blanks else []
    L += ['', '## Layout notes', ''] + [f'- page {f["page"]}: {f["note"]}' for f in voices['flags']] or ['- none']
    how = bar_counts.how(fused['systems'])
    L += [f'- page {s["page"]} system {s["system"] + 1}: {c}' + (how[places.slot(s)] if bar_counts.COUNTED.search(c) else '') for s in fused['systems'] for c in s['conflicts']]
    if any(system_cuts.CROWDED in c for s in fused['systems'] for c in s['conflicts']):
        L += [f'- If one of the systems noted above as more than one is two on the page, say it: {system_cuts.how("P", "K")}, P the page and K its number on the page.']
    L += [f'- page {x["page"]} system {x["system"] + 1}: {questions.said_aside(x)}' for x in fused.get('set_aside') or []]
    open(os.path.join(out, 'out', 'report.md'), 'w').write('\n'.join(L) + '\n')
    print('report:', os.path.join(out, 'out', 'report.md'))
    return audio


if __name__ == '__main__':
    main()
