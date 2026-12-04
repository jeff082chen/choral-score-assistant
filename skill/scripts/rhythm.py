"""CV route to MIDI: durations typed per staff line + reviewed pitches (notes_final.json) -> score.json.

usage:
  rhythm.py draft job.json --part "Bass" [--voice 1] [--meter 4/4] [--out rhythm_Bass.txt]
      first guess from notehead type, beams/flags, dots - rests are NOT detected; every bar whose sum differs
      from the meter is flagged "# !". Fix it by reading the review sheets.
  rhythm.py build job.json --rhythm "Bass=rhythm_Bass.txt" [--rhythm ...] [--out work/score.json] [--draft]
      -> score.json (then validate.py, midi.py). Any error = exit 1 and no score.json (unless --draft:
      written as score.DRAFT.json, which midi.py only accepts with --draft).

grammar (one line per staff line, tokens separated by blanks; '#' starts a comment only at line start
or after a blank, so "q=F#3" is a pitch, not a comment - the v1 bug):
  @SID  or  @SID v2   following tokens consume that staff's chord groups (voice 2 only) in x order
  @-                  a line without detected notes (tacet bars)
  [3/4] [6/8] ...     meter from here on            {q=112} {q.=60} {h=60}   tempo mark
  [pickup]            the next bar may be short (only before the first bar)
  |                   barline: every bar must add up to the meter
  q h. e/3 s/5:4 w t  a note event consuming ONE chord group (all its heads sound together)
  ~q                  tied from the previous event of this voice (same pitches continue)
  q=F#3+A3            explicit pitches, consumes nothing      x   skip one detected group (not sounding)
  rq re. R R*8        rests; R = a whole bar of the current meter
"""
import argparse, json, os, re, sys
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, die, write_json_atomic, EXIT_BLOCKED
import music
import score as S

BASE = {'w': Fr(4), 'h': Fr(2), 'q': Fr(1), 'e': Fr(1, 2), 's': Fr(1, 4), 't': Fr(1, 8)}
TOK = re.compile(r'^(~?)(r?)([whqest])(\.{0,2})(?:/(\d+)(?::(\d+))?)?(?:=((?:[A-G](?:##|#|bb|b|x)?-?\d)(?:\+[A-G](?:##|#|bb|b|x)?-?\d)*))?$')
DEFAULT_NORMAL = {2: 3, 3: 2, 4: 3, 5: 4, 6: 4, 7: 4, 9: 8}


def dur_of(base, dots, tn=None, tm=None):
    d = BASE[base]
    add = d
    for _ in range(len(dots)):
        add /= 2; d += add
    if tn:
        n = int(tn)
        m = int(tm) if tm else DEFAULT_NORMAL.get(n)
        if m is None:
            raise ValueError(f'tuplet /{n} needs an explicit normal count, e.g. /{n}:{n - 1}')
        d = d * Fr(m, n)
    return d


def strip_comment(line):
    return re.split(r'(?:^|\s)#', line, maxsplit=1)[0].strip()


def parse(path):
    lines = []
    for no, raw in enumerate(open(path, encoding='utf-8'), 1):
        raw = strip_comment(raw)
        if not raw:
            continue
        m = re.match(r'^@(\S+)(?:\s+v(\d+))?\s*(.*)$', raw)
        if not m:
            raise ValueError(f'line {no}: must start with @SID (or @-): {raw[:40]!r}')
        sid = None if m.group(1) == '-' else m.group(1)
        items = []
        for t in m.group(3).split():
            if t == '|':
                items.append(dict(kind='bar'))
            elif t == '[pickup]':
                items.append(dict(kind='pickup'))
            elif re.fullmatch(r'\[\d+/\d+\]', t):
                items.append(dict(kind='meter', value=t[1:-1]))
            elif t.startswith('{'):
                mm = re.fullmatch(r'\{([whqest])(\.*)=(\d+(?:\.\d+)?)\}', t)
                if not mm:
                    raise ValueError(f'line {no}: bad tempo {t}')
                items.append(dict(kind='tempo', beat=dur_of(mm.group(1), mm.group(2)), bpm=float(mm.group(3))))
            elif t == 'x':
                items.append(dict(kind='skip'))
            elif re.fullmatch(r'R(\*\d+)?', t):
                items.append(dict(kind='mrest', n=int(t[2:]) if '*' in t else 1))
            else:
                mm = TOK.match(t)
                if not mm:
                    raise ValueError(f'line {no}: bad token {t!r}')
                tie, rest, base, dots, tn, tm, pitch = mm.groups()
                d = dur_of(base, dots, tn, tm)
                tup = f'{tn}:{tm or DEFAULT_NORMAL.get(int(tn))}' if tn else None
                items.append(dict(kind='rest' if rest else 'note', dur=d, tie=bool(tie), tuplet=tup,
                                  pitches=pitch.split('+') if pitch else None, line=no))
        lines.append(dict(sid=sid, voice=int(m.group(2)) if m.group(2) else None, items=items, line=no))
    return lines


def groups_of(rec, voice):
    gs = {}
    for n in rec['notes']:
        if voice and n.get('voice', 1) != voice:
            continue
        gs.setdefault(n.get('group', n['x']), []).append(n)
    return [gs[k] for k in sorted(gs, key=lambda k: min(n['x'] for n in gs[k]))]


def build_part(lines, recs, pid, errs):
    measures, events, tempos, attrs = [], [], [], []
    meter, t_in_bar, bar_events, pickup_next = None, Fr(0), [], False
    last_pitches = {}
    cur = [0]                       # index of the bar being filled (voice-2 lines rewind to their staff's first bar)
    start_bar = {}

    def close_bar(lineno):
        nonlocal t_in_bar, bar_events, pickup_next
        if meter is None:
            errs.append(f'{pid}: bar before any [meter] (line {lineno})'); return
        L = S.meter_len(meter)
        if cur[0] < len(measures):              # a further voice of bars that already exist
            m = measures[cur[0]]
            if t_in_bar != S.F(m['length']):
                errs.append(f'{pid} bar {cur[0] + 1} (line {lineno}): this voice sums to {t_in_bar}, bar is {m["length"]}')
        else:
            pick = pickup_next and not measures
            if t_in_bar != L and not pick:
                errs.append(f'{pid} bar {len(measures) + 1} (line {lineno}): sums to {t_in_bar}, meter {meter} needs {L}')
            measures.append(dict(i=len(measures), number=str(len(measures) + (0 if pick else 1)), time=meter,
                                 length=S.fs(t_in_bar if pick else L), pickup=bool(pick), page=None, repeat_start=False,
                                 repeat_end=0, ending=None, jumps=[]))
        for e in bar_events:
            e['measure'] = cur[0]
            e['id'] = S.event_id(pid, e['measure'], 1, e['voice'], S.F(e['onset']))
            for k, n in enumerate(e['notes']):
                n['id'] = f'{e["id"]}.n{k}'
        events.extend(bar_events)
        t_in_bar, bar_events, pickup_next = Fr(0), [], False
        cur[0] += 1
    for ln in lines:
        if ln['voice'] and ln['voice'] > 1 and ln['sid'] in start_bar:
            if t_in_bar or bar_events:
                errs.append(f'line {ln["line"]}: previous line ends inside a bar')
            cur[0] = start_bar[ln['sid']]
        else:
            cur[0] = len(measures)
            start_bar.setdefault(ln['sid'], cur[0])
        rec = recs.get(ln['sid']) if ln['sid'] else None
        if ln['sid'] and rec is None:
            errs.append(f'line {ln["line"]}: unknown staff {ln["sid"]!r}')      # checked BEFORE use (v1: KeyError)
            continue
        grp = groups_of(rec, ln['voice']) if rec else []
        k = 0
        voice = str(ln['voice'] or 1)
        for it in ln['items']:
            kd = it['kind']
            if kd == 'meter':
                meter = it['value']
                if not measures or measures[-1]['time'] != meter:
                    attrs.append(dict(part=pid, staff=None, measure=len(measures), offset='0', time=meter))
            elif kd == 'tempo':
                tempos.append(dict(measure=len(measures), offset=S.fs(t_in_bar), bpm=it['bpm'], beat=S.fs(it['beat'])))
            elif kd == 'pickup':
                pickup_next = True
            elif kd == 'bar':
                close_bar(ln['line'])
            elif kd == 'mrest':
                if meter is None:
                    errs.append(f'line {ln["line"]}: R before [meter]'); continue
                for _ in range(it['n']):
                    if t_in_bar:
                        errs.append(f'line {ln["line"]}: R inside a started bar')
                    bar_events.append(dict(part=pid, staff=1, voice=voice, onset='0', dur=S.fs(S.F(measures[cur[0]]['length']) if cur[0] < len(measures) else S.meter_len(meter)), rest=True,
                                           grace=False, tuplet=None, notes=[], lyrics=[], status='typed'))
                    t_in_bar = S.F(bar_events[-1]['dur'])
                    close_bar(ln['line'])
            elif kd == 'rest':
                bar_events.append(dict(part=pid, staff=1, voice=voice, onset=S.fs(t_in_bar), dur=S.fs(it['dur']), rest=True,
                                       grace=False, tuplet=it['tuplet'], notes=[], lyrics=[], status='typed'))
                t_in_bar += it['dur']
            elif kd == 'skip':
                if k >= len(grp):
                    errs.append(f'line {ln["line"]}: x but no detected group left'); continue
                k += 1
            elif kd == 'note':
                if it['pitches']:
                    ps = [music.parse_pitch(p) for p in it['pitches']]
                    src = None
                else:
                    if k >= len(grp):
                        errs.append(f'line {ln["line"]}: more note tokens than detected chord groups ({len(grp)})'); continue
                    g = grp[k]; k += 1
                    ps = [(n['letter'], n['alter'], n['octave']) for n in sorted(g, key=lambda n: n['midi'])]
                    src = g
                notes = []
                for j, (st, al, oc) in enumerate(ps):
                    tie = None
                    if it['tie']:
                        if (st, al, oc) in last_pitches.get(voice, set()):
                            tie = 'stop'
                        else:
                            errs.append(f'line {ln["line"]}: ~ but {st}{al:+d}{oc} was not sounding before')
                    nt = dict(step=st, alter=al, octave=oc, printed=None, tie=tie, locked=True, src=dict(engine='cv'))
                    if src:
                        h = next((h for h in src if (h['letter'], h['octave']) == (st, oc)), None)
                        if h:
                            nt['src'] = dict(engine='cv', page=rec['page'], x=h['x'], y=h['y'], cv_id=h['id'])
                    notes.append(nt)
                if it['tie']:
                    for e in reversed(events + bar_events):
                        if e['voice'] == voice and not e['rest']:
                            for n in e['notes']:
                                if (n['step'], n['alter'], n['octave']) in {(x['step'], x['alter'], x['octave']) for x in notes}:
                                    n['tie'] = 'continue' if n.get('tie') == 'stop' else 'start'
                            break
                last_pitches[voice] = {(n['step'], n['alter'], n['octave']) for n in notes}
                bar_events.append(dict(part=pid, staff=1, voice=voice, onset=S.fs(t_in_bar), dur=S.fs(it['dur']), rest=False,
                                       grace=False, tuplet=it['tuplet'], notes=notes, lyrics=[], status='typed'))
                t_in_bar += it['dur']
        if ln['sid'] and k != len(grp):
            errs.append(f'{ln["sid"]}{" v" + voice if ln["voice"] else ""}: consumed {k} of {len(grp)} detected chord groups')
    if t_in_bar or bar_events:
        errs.append(f'{pid}: the last bar is not closed with "|" ({t_in_bar} quarters pending)')
    return measures, events, tempos, attrs


def guess(g):
    n = g[0]
    if n.get('hollow'):
        base = 'h' if n.get('stem') else 'w'
    else:
        base = {0: 'q', 1: 'e', 2: 's', 3: 't'}.get(max(x.get('beams', 0) for x in g), 't')
    return ('~' if all(x.get('tie_prev') for x in g) else '') + base + '.' * int(max(x.get('dots', 0) or 0 for x in g))


def cmd_draft(a):
    job = load_job(a.job)
    recs = [r for r in json.load(open(wpath(job, a.notes))) if r['part'] == a.part]
    if not recs:
        die(f'no staff of part {a.part!r} in {a.notes}')
    out = [f'# rhythm draft for {a.part} - rests are NOT detected; fix every bar flagged with "# !"', f'# grammar: rhythm.py --help']
    first = True
    for r in recs:
        toks = [f"@{r['sid'].replace(' ', '_')}" + (f' v{a.voice}' if a.voice else '')]
        if first:
            toks.append(f'[{a.meter}]'); first = False
        s_ = r['s']
        bars = sorted(r['bars'])
        edges = [r['x0']] + bars + [r['x1']]
        flags = []
        for j in range(len(edges) - 1):
            sa, sb = edges[j], edges[j + 1]
            if sb - sa < 2 * s_:
                continue
            gs = [g for g in groups_of(r, a.voice) if sa <= min(n['x'] for n in g) < sb]
            if not gs:
                toks.append('R |'); continue
            seq = [guess(g) for g in gs]
            total = sum((dur_of(*TOK.match(t).groups()[2:4]) for t in seq), Fr(0))
            toks.append(' '.join(seq) + ' |')
            if total != S.meter_len(a.meter):
                flags.append(f'bar {j + 1} of this line sums to {total}')
        out.append(' '.join(toks))
        out += [f'# ! {f}' for f in flags]
    path = wpath(job, a.out or f"rhythm_{re.sub(r'[^A-Za-z0-9]+', '_', a.part)}.txt")
    open(path, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
    print('draft ->', path, '(SIDs with blanks are written with "_"; both spellings are accepted)')


def cmd_build(a):
    job = load_job(a.job)
    recs = {r['sid']: r for r in json.load(open(wpath(job, a.notes)))}
    recs.update({k.replace(' ', '_'): v for k, v in list(recs.items())})
    errs, parts, all_ev, all_t, all_a, measures = [], [], [], [], [], None
    for k, spec in enumerate(a.rhythm):
        if '=' not in spec:
            die('--rhythm needs PART=file')
        pname, rfile = spec.split('=', 1)
        path = rfile if os.path.isabs(rfile) else wpath(job, rfile)
        try:
            lines = parse(path)
        except ValueError as ex:
            errs.append(f'{rfile}: {ex}'); continue
        pid = f'P{k + 1}'
        ms, evs, tms, ats = build_part(lines, recs, pid, errs)
        if measures is None:
            measures = ms
        elif [m['length'] for m in ms] != [m['length'] for m in measures]:
            errs.append(f'{pname}: {len(ms)} bars with lengths that differ from the first part ({len(measures)} bars)')
        parts.append(dict(id=pid, name=pname, staves=1, group=None))
        all_ev += evs; all_a += ats
        all_t = all_t or tms
    for e in errs:
        print('ERROR', e)
    sc = dict(schema=S.SCHEMA, meta=dict(sources=[dict(engine='cv+rhythm', files=a.rhythm)]), parts=parts,
              measures=measures or [], attrs=all_a + [dict(part=p['id'], staff=1, measure=0, offset='0',
                                                           clef='treble') for p in parts], tempos=all_t, events=all_ev)
    out = a.out or wpath(job, 'score.json')
    if errs:
        if not a.draft:
            print(f'{len(errs)} errors: nothing written (fail-closed); --draft writes a marked draft')
            sys.exit(EXIT_BLOCKED)
        out = out.replace('.json', '.DRAFT.json')
    S.save(sc, out)
    print(f'{len(parts)} parts, {len(sc["measures"])} bars, {len(all_ev)} events -> {out}')
    if errs:
        sys.exit(EXIT_BLOCKED)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('draft'); p.add_argument('job'); p.add_argument('--part', required=True)
    p.add_argument('--voice', type=int, default=None); p.add_argument('--meter', default='4/4')
    p.add_argument('--out', default=''); p.add_argument('--notes', default='notes_final.json')
    p = sp.add_parser('build'); p.add_argument('job'); p.add_argument('--rhythm', action='append', required=True)
    p.add_argument('--notes', default='notes_final.json'); p.add_argument('--out', default='')
    p.add_argument('--draft', action='store_true')
    a = ap.parse_args()
    {'draft': cmd_draft, 'build': cmd_build}[a.cmd](a)


if __name__ == '__main__':
    main()
