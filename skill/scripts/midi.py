"""Practice MIDI from the reviewed score.json: explicit playback plan, strict readback verification, and
publishing only after every check passed (v2.2; release levels 2.3).

usage:
  midi.py parts work/score.json                                        list part ids/names/notes/ranges
  midi.py build work/score.json OUT.mid [--job job.json] [--keep "P1,P4"] [--program "P4=choir,P5=piano"]
          [--focus P4] [--others-volume 40] [--pan "P1=30,P4=90"] [--tempo-scale 0.8] [--tempo 60]
          [--measures 3-10] [--count-in 2] [--order "0-7,0-3,8-20"] [--swing dotted8] [--each OUTDIR] [--each-minus DIR]
          [--unison split|reattack] [--draft] [--release final|checked]
  midi.py verify work/score.json OUT.mid [same selection options]     re-read a MIDI file and compare strictly
  midi.py audio IN.mid OUT.(wav|mp3|m4a) [--soundfont FILE]          render with fluidsynth (+ ffmpeg)

Playback plan (one function chain, also used by the validator through the same order):
  score.json -> playback order (repeats/voltas; D.C./D.S./Coda need an explicit order: job "playback.order" or
  --order, never both different) -> part/voice selection -> rhythm interpretation (only rules printed in the
  score and enabled explicitly, e.g. --swing dotted8 for "dotted 8th + 16th = triplet") -> tie chains ->
  sounding pitch -> tempo/meter map (+ count-in in beats of the first meter) -> ticks = round(position * 960) from
  ABSOLUTE positions -> lanes (one MIDI channel per part, or per voice where two voices of a part hold the same
  pitch at once: --unison split [default] keeps both notes exactly; --unison reattack merges them and the loss
  is reported in the manifest).
Verification (every candidate file, before it gets its final name):
  strict multiset of (channel, pitch, on, off) against the plan (v2.1 compared onsets + sounding unions, which
  passed [0,10]/[5,15] vs [0,15]/[5,10]); an INDEPENDENT expectation recomputed from score.json by playcheck.py
  (own tie chaining, own timing) must agree per part; tempo map, meters, programs, volume, pan, end time.
Release: formal output needs qa.release_gate('midi'): complete source range, no blocking validator errors,
pitch+rhythm review records current for every delivered event, the required page checks run on this revision
(when notes are linked to the page images). --release checked (2.3): review of the risk bars + a random sample
(check.py sample) -> NAME.CHECKED.mid. Otherwise only --draft writes NAME.DRAFT.mid.
Exit codes: 0 published, 1 blocked/verification failed (nothing formal written), 2 usage, 3 missing tool.
"""
import argparse, json, os, shutil, subprocess, sys
from collections import defaultdict, Counter
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))
import music
from score import load, F, fs, measure_starts, content_revision
from common import die, EXIT_BLOCKED, EXIT_DEPENDENCY, file_hash

PPQ = 960
ALIAS = {'piano': 0, 'choir': 52, 'aahs': 52, 'oohs': 53, 'voice': 53, 'synth-voice': 54, 'organ': 19,
         'church-organ': 19, 'strings': 48, 'violin': 40, 'viola': 41, 'cello': 42, 'contrabass': 43,
         'acoustic-bass': 32, 'pizzicato': 45, 'flute': 73, 'oboe': 68, 'clarinet': 71, 'bassoon': 70, 'horn': 60,
         'trumpet': 56, 'trombone': 57, 'harp': 46, 'vibraphone': 11, 'marimba': 12, 'guitar': 24}
PIANO_WORDS = ('piano', 'pno', 'klavier', 'keyboard', 'kbd', '鋼琴', '钢琴')
DBASS_WORDS = ('double bass', 'contrabass', 'kontrabass', 'string bass', 'd.b.', 'db.')
VELOCITY = 80


def prog(v):
    v = str(v).strip().lower()
    p = int(v) if v.isdigit() else ALIAS.get(v)
    if p is None or not 0 <= p <= 127:
        die(f'unknown instrument {v!r}: GM number 0-127 or one of {sorted(ALIAS)}')
    return p


def default_program(part):
    """explicit metadata first (part['midi_program'] from the MusicXML instrument or set_part), then the instrument
    table of music.py for accompaniment parts (2.3: organ, harp, guitar, strings, winds ...), names only as a
    fallback; voices and anything unidentified: piano (3.0.1)"""
    if part.get('midi_program') is not None:
        return int(part['midi_program'])
    g = music.instrument_guess(part.get('name'))
    if (part.get('role') or g['role']) == 'accompaniment' and g['matched']:
        return int(g['program'])
    nm = (part.get('name') or '').lower()
    if any(w in nm for w in DBASS_WORDS):
        return 32
    if any(w in nm for w in PIANO_WORDS):
        return 0
    # 3.0.1 (user request): sung parts play as piano unless a program is given (--program, job playback.programs,
    # or set_part midi_program) - a piano attack makes pitch and rhythm easier to follow than choir aahs (was 52)
    return 0


def kv(s):
    out = {}
    for part in [p for p in s.split(',') if p.strip()]:
        k, v = part.rsplit('=', 1)
        out[k.strip()] = v.strip()
    return out


def resolve_parts(sc, names):
    """exact id or exact (case-insensitive) name; ambiguous or unknown -> error (v1 used substring match)."""
    out = []
    for nme in names:
        hit = [p['id'] for p in sc['parts'] if p['id'] == nme] or \
              [p['id'] for p in sc['parts'] if p['name'].lower() == nme.lower()]
        if not hit:
            die(f'part {nme!r} not found; parts: ' + ', '.join(f'{p["id"]}={p["name"]}' for p in sc['parts']))
        if len(hit) > 1:
            die(f'part name {nme!r} is ambiguous ({hit}); use the part id')
        out.append(hit[0])
    return out


# ----------------------------------------------------------------------------- playback order
def parse_order(spec):
    """'0-7,0-3,8-20' | [0, '1-3', ...] -> [0, 1, ...]"""
    if spec is None:
        return None
    items = spec.split(',') if isinstance(spec, str) else spec
    order = []
    for x in items:
        x = str(x).strip()
        if not x:
            continue
        if '-' in x[1:]:
            a, b = x.split('-', 1)
            a, b = int(a), int(b)
            if b < a:
                die(f'playback order range {x} runs backwards')
            order += list(range(a, b + 1))
        else:
            order.append(int(x))
    return order


def resolve_order(cli, job):
    """one source of truth: job.json playback.order, or --order; both given and different -> error"""
    j = parse_order((job or {}).get('playback', {}).get('order')) if job else None
    c = parse_order(cli) if cli else None
    if j and c and j != c:
        die('--order differs from job.json playback.order: keep one (job.json is the record of what was decided)')
    return c or j


def playback_order(sc, explicit=None):
    """list of measure indices in performance order. Repeat barlines and volta endings expand automatically;
    jumps (D.C., D.S., Coda, Fine) need `explicit`, which the validator checks against the print."""
    if explicit:
        return list(explicit)
    ms = sc['measures']
    if any(m.get('jumps') for m in ms):
        die('score has D.C./D.S./Coda/Fine: pass the playback order explicitly (job "playback.order" or --order)',
            EXIT_BLOCKED)
    order, i, start, passes = [], 0, 0, defaultdict(int)
    guard = 0
    while i < len(ms):
        guard += 1
        if guard > 20 * len(ms) + 100:
            die('repeat structure did not terminate - check repeat barlines', EXIT_BLOCKED)
        m = ms[i]
        if m.get('repeat_start'):
            start = i
        ending = m.get('ending')
        p = passes[start] + 1
        if ending and p not in [int(x) for x in str(ending).split(',')]:
            i += 1
            continue
        order.append(i)
        if m.get('repeat_end') and passes[start] < m['repeat_end']:
            passes[start] += 1
            i = start
            continue
        i += 1
    return order


# ----------------------------------------------------------------------------- rhythm interpretation
def beat_unit(time):
    a, b = (int(x) for x in time.split('/'))
    if b == 8 and a % 3 == 0 and a > 3:
        return Fr(3, 2)
    return Fr(4, b)


def swing_map(raw, sc, occ, rule):
    """Printed performance rule 'dotted 8th + 16th = triplet quarter + eighth' (rule 'dotted8'): inside each
    quarter beat of each voice whose only inner boundary is at 3/4 of the beat, move it to 2/3. Beats with any
    other subdivision stay straight (reported). Applied to note starts AND ends before ties are merged."""
    if not rule:
        return 0, []
    if rule != 'dotted8':
        die(f'unknown swing rule {rule!r} (dotted8)')
    occ_start = {k: t0 for k, (mi, t0) in enumerate(occ)}
    by = defaultdict(set)
    for r in raw:
        t0 = occ_start[r['occ']]
        for pos in (r['on'], r['off']):
            rel = pos - t0
            b = rel - (rel % 1)
            if rel % 1:
                by[(r['occ'], r['part'], r['staff'], r['voice'], b)].add(rel % 1)
    swing, straight = set(), []
    for k, fr in by.items():
        mi = occ[k[0]][0]
        if beat_unit(sc['measures'][mi]['time']) != 1:
            continue
        if fr == {Fr(3, 4)}:
            swing.add(k)
        elif Fr(3, 4) in fr:
            straight.append(f'm{mi} beat {k[4]} {k[1]}/s{k[2]}v{k[3]}: mixed subdivision {sorted(map(str, fr))} kept straight')
    n = 0
    for r in raw:
        t0 = occ_start[r['occ']]
        for fld in ('on', 'off'):
            rel = r[fld] - t0
            b = rel - (rel % 1)
            # an end exactly on the beat that belongs to the previous beat is unaffected; only 3/4 moves
            if rel % 1 == Fr(3, 4) and (r['occ'], r['part'], r['staff'], r['voice'], b) in swing:
                r[fld] = t0 + b + Fr(2, 3)
                r['swung'] = True
                n += 1
    return n, straight


# ----------------------------------------------------------------------------- notes to play
GRACE_Q = Fr(1, 8)          # length of one sounding grace note in quarters (a 32nd)


def playback_notes(sc, parts, mrange=None, order=None, swing=None):
    """-> (notes [dict(part, staff, voice, pitch, on, off, ids)], occurrences [(measure, abs_start)], total
    quarters, problems, info). Positions are absolute quarters (Fractions) from the first played bar."""
    starts, _ = measure_starts(sc)
    order = order or playback_order(sc)
    if mrange:
        order = [i for i in order if mrange[0] <= i <= mrange[1]]
    occ, t = [], Fr(0)
    for i in order:
        occ.append((i, t))
        t += F(sc['measures'][i]['length'])
    total = t
    by_m = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts and not e['rest'] and not e['grace']:
            by_m[e['measure']].append(e)
    pmap = {p['id']: p for p in sc['parts']}
    raw, problems = [], []
    for k, (mi, t0) in enumerate(occ):
        for e in by_m.get(mi, []):
            on = t0 + F(e['onset'])
            for n in e['notes']:
                d = F(n.get('dur', e['dur']))
                raw.append(dict(part=e['part'], staff=e['staff'], voice=e.get('lv') or e['voice'], step=n['step'],
                                octave=n['octave'], pitch=music.sounding_key(n, pmap[e['part']]),
                                on=on, off=on + d, tie=n.get('tie'), occ=k, id=n['id'], ids=[n['id']]))
    n_sw, straight = swing_map(raw, sc, occ, swing)
    # v2.2: grace notes sound on the beat, each GRACE_Q long, taken from the start of their main note (v2.1 left
    # them silent). A grace whose main note cannot be found is reported, not guessed.
    gr = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts and e['grace'] and not e['rest']:
            gr[(e['measure'], e['part'], e['staff'], e.get('lv') or e['voice'], F(e['onset']))].append(e)
    for (mi, part, staff, v, on_), ges in gr.items():
        ges.sort(key=lambda e: e['id'])
        for k, (mi2, t0) in enumerate(occ):
            if mi2 != mi:
                continue
            main = [r for r in raw if r['occ'] == k and r['part'] == part and r['staff'] == staff and r['voice'] == v
                    and r['on'] == t0 + on_]
            if not main:
                problems.append(f'grace {ges[0]["id"]}: no main note at its onset - not played')
                continue
            g = min(GRACE_Q, (min(r['off'] for r in main) - main[0]['on']) / (2 * (len(ges) + 1)))
            for i, e in enumerate(ges):
                for n in e['notes']:
                    raw.append(dict(part=part, staff=staff, voice=v, step=n['step'], octave=n['octave'],
                                    pitch=music.sounding_key(n, pmap[part]),
                                    on=main[0]['on'] + i * g, off=main[0]['on'] + (i + 1) * g, tie=None, occ=k,
                                    id=n['id'], ids=[n['id']], grace=True))
            for r in main:
                r['on'] = r['on'] + len(ges) * g
    # tie chains: a stop/continue note joins the open note of the same part/staff/pitch that ends exactly at its
    # onset - same (logical) voice first, another voice only when no same-voice start exists (reported)
    raw.sort(key=lambda r: (r['on'], r['pitch']))
    open_ = {}
    out = []
    xvoice = 0
    for r in raw:
        kv_ = (r['part'], r['staff'], r['voice'], r['pitch'])
        cand = open_.get(kv_)
        if not (cand and cand['off'] == r['on']):
            cand = next((o for (p_, s_, v_, pi_), o in open_.items() if (p_, s_, pi_) == (r['part'], r['staff'], r['pitch'])
                         and o['off'] == r['on']), None) if r['tie'] in ('stop', 'continue') else None
            if cand:
                xvoice += 1
        if r['tie'] in ('stop', 'continue') and cand:
            cand['off'] = r['off']
            cand['ids'].append(r['id'])
            if r['tie'] == 'stop':
                for k_ in [k_ for k_, o in open_.items() if o is cand]:
                    del open_[k_]
            continue
        if r['tie'] in ('stop', 'continue'):
            if not (mrange and r['occ'] == 0):
                problems.append(f'tie into {r["id"]} has no sounding start - played as a new note')
        out.append(r)
        if r['tie'] in ('start', 'continue'):
            open_[kv_] = r
    info = dict(swung_boundaries=n_sw, straight_beats=straight, cross_voice_ties=xvoice)
    return out, occ, total, problems, info


def tempo_map(sc, occ, scale=1.0, fixed=None):
    """[(abs_pos, us_per_quarter)] following the occurrences; tempo-scale keeps the map's proportions."""
    if fixed:
        return [(Fr(0), int(round(60e6 / (fixed * scale))))], []
    warn = []
    tms = sorted(sc['tempos'], key=lambda t: (t['measure'], F(t['offset'])))
    if not tms:
        warn.append('no tempo marking in the score: 100 bpm assumed (pass --tempo)')
        return [(Fr(0), int(round(60e6 / (100 * scale))))], warn
    out = []
    cur = None
    for mi, t0 in occ:
        here = [t for t in tms if t['measure'] == mi]
        before = [t for t in tms if t['measure'] < mi]
        if cur is None and before:
            cur = before[-1]
            out.append((t0, cur))
        for t in here:
            out.append((t0 + F(t['offset']), t))
            cur = t
    if not out or out[0][0] != 0:
        first = out[0][1] if out else tms[0]
        out.insert(0, (Fr(0), first))
    res = []
    for pos, t in out:
        qpm = t['bpm'] * float(F(t['beat']))           # beats of `beat` quarterLength -> quarters per minute
        us = int(round(60e6 / (qpm * scale)))
        if not res or res[-1][1] != us:
            res.append((pos, us))
    return res, warn


def ticks(pos):
    x = pos * PPQ
    return int(round(x)), x.denominator != 1


# ----------------------------------------------------------------------------- plan -> file
def plan(sc, parts, programs=None, focus=None, others_volume=45, pans=None, scale=1.0, fixed_tempo=None, mrange=None,
         count_in=0, order=None, swing=None, unison='split', split_voices=False):
    """everything the file will contain, computed once from score.json (no file I/O)"""
    programs, pans, focus = programs or {}, pans or {}, focus or []
    order = playback_order(sc, order)
    notes, occ, total, problems, info = playback_notes(sc, parts, mrange, order, swing)
    tmap, warn = tempo_map(sc, occ, scale, fixed_tempo)
    first_time = sc['measures'][occ[0][0]]['time'] if occ else '4/4'
    bu = beat_unit(first_time)
    shift = bu * int(count_in or 0)
    pname = {p['id']: p for p in sc['parts']}
    # lanes: one per part; a part whose voices overlap on one pitch is split per voice (exact) unless reattack
    overl = {}
    for pid in parts:
        ivs = defaultdict(list)
        for n in notes:
            if n['part'] == pid:
                ivs[n['pitch']].append((n['on'], n['off'], (n['staff'], n['voice'])))
        c = 0
        for p_, lst in ivs.items():
            lst.sort()
            for (a1, b1, v1), (a2, b2, v2) in zip(lst, lst[1:]):
                if a2 < b1:
                    c += 1
        overl[pid] = c
    lanes = []
    lossy = 0
    perc = {pid for pid in parts if pname[pid].get('percussion')}
    for pid in parts:
        if pid in perc:                       # 2.3: percussion plays on the GM drum channel, one lane per part
            lanes.append((pid, None))
            lossy += overl[pid]
        elif split_voices or (overl[pid] and unison == 'split'):
            vs = sorted({(n['staff'], n['voice']) for n in notes if n['part'] == pid}, key=str)
            lanes += [(pid, sv) for sv in vs] or [(pid, None)]
        else:
            lanes.append((pid, None))
            lossy += overl[pid]
    free = [c for c in range(16) if c != 9]
    mel = [ln for ln in lanes if ln[0] not in perc]
    if len(mel) > len(free):
        die(f'{len(mel)} lanes need more than the 15 melodic MIDI channels: select fewer parts, or '
            '--unison reattack (lossy, reported)', EXIT_BLOCKED)
    channels, k_ = [], 0
    for ln in lanes:
        if ln[0] in perc:
            channels.append(9)
        else:
            channels.append(free[k_]); k_ += 1
    lane_notes, expected, expected_parts, rounding = [], [], [], 0
    for ci, (pid, sv) in enumerate(lanes):
        ch = channels[ci]
        evs = []
        for n in notes:
            if n['part'] != pid or (sv is not None and (n['staff'], n['voice']) != sv):
                continue
            a, ra = ticks(n['on'] + shift)
            b, rb = ticks(n['off'] + shift)
            rounding += ra + rb
            if b <= a:
                problems.append(f'{n["id"]}: zero length after rounding')
                continue
            evs.append((ch, n['pitch'], a, b, n['ids'][0]))
        lane_notes.append(evs)
        expected += [x[:4] for x in evs]
        expected_parts += [pid] * len(evs)
    vol = {pid: (110 if not focus else (115 if pid in focus else others_volume)) for pid in parts}
    if len(perc) > 1:                       # one drum channel: one volume for all percussion parts
        v_ = max(vol[p_] for p_ in perc)
        for p_ in perc:
            vol[p_] = v_
    bt_ = int(bu * PPQ)
    for k in range(int(count_in or 0)):     # the count-in clicks are part of what the file must contain (2.3)
        expected.append((9, 76 if k else 77, k * bt_, k * bt_ + bt_ // 4))
        expected_parts.append(None)
    meters = []
    last_ts = None
    for mi, pos in occ:
        ts = sc['measures'][mi]['time']
        if ts != last_ts:
            meters.append((ticks(pos + shift)[0] if meters else 0, ts))     # the count-in is in the first meter
            last_ts = ts
    tempo_ticks = [(ticks(pos + shift)[0] if pos > 0 else 0, us) for pos, us in tmap]
    if rounding:
        problems.append(f'{rounding} note boundaries are not exact at PPQ {PPQ} (rounded to the nearest tick, '
                        f'max error 1/{2 * PPQ} quarter)')
    return dict(parts=parts, lanes=[dict(part=pid, voice=(f's{sv[0]} v{sv[1]}' if sv else None), channel=channels[i],
                                         program=0 if pid in perc else programs.get(pid, default_program(pname[pid])),
                                         volume=max(0, min(127, int(vol[pid]))),
                                         pan=64 if (pid in perc and len(perc) > 1) else max(0, min(127, int(pans.get(pid, 64)))),
                                         name=f'{pid} {pname[pid]["name"]}' + (f' s{sv[0]} v{sv[1]}' if sv else ''))
                                    for i, (pid, sv) in enumerate(lanes)],
                lane_notes=lane_notes, expected=expected, expected_parts=expected_parts, tempo=tempo_ticks, meters=meters, count_in=int(count_in or 0),
                beat_ticks=int(bu * PPQ), end_tick=ticks(total + shift)[0], total_quarters=total, order=order,
                occ=[(mi, fs(t0)) for mi, t0 in occ], problems=problems, warnings=warn, info=info,
                unison=dict(policy=unison if not split_voices else 'split', overlaps=overl, lossy_overlaps=lossy),
                swing=swing, mrange=list(mrange) if mrange else None)


def build(sc, out, parts, programs, focus, others_volume, pans, scale, fixed_tempo, mrange, count_in, explicit_order,
          split_voices=False, swing=None, unison='split'):
    """library helper (2.1 signature): plan + write, NO release gate and NO verification - callers that deliver
    files use the CLI (cmd_build), which verifies before publishing"""
    pl = plan(sc, parts, programs, focus, others_volume, pans, scale, fixed_tempo, mrange, count_in, explicit_order,
              swing, unison, split_voices)
    write_midi(pl, out)
    return dict(pl, notes=len(pl['expected']))


def write_midi(pl, path):
    import mido
    mf = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    t0 = mido.MidiTrack()
    mf.tracks.append(t0)
    t0.append(mido.MetaMessage('track_name', name='tempo', time=0))
    meta = [(tk, mido.MetaMessage('set_tempo', tempo=us)) for tk, us in pl['tempo']]
    for tk, ts in pl['meters']:
        a, b = ts.split('/')
        meta.append((tk, mido.MetaMessage('time_signature', numerator=int(a), denominator=int(b))))
    meta.sort(key=lambda x: (x[0], x[1].type != 'time_signature'))
    now = 0
    for tk, msg in meta:
        t0.append(msg.copy(time=tk - now))
        now = tk
    t0.append(mido.MetaMessage('end_of_track', time=max(0, pl['end_tick'] - now)))
    for lane, evs in zip(pl['lanes'], pl['lane_notes']):
        ch = lane['channel']
        tr = mido.MidiTrack()
        mf.tracks.append(tr)
        tr.append(mido.MetaMessage('track_name', name=lane['name'], time=0))
        tr.append(mido.Message('program_change', channel=ch, program=lane['program'], time=0))
        tr.append(mido.Message('control_change', channel=ch, control=7, value=lane['volume'], time=0))
        tr.append(mido.Message('control_change', channel=ch, control=10, value=lane['pan'], time=0))
        msgs = []
        for c, p, a, b, _ in evs:
            msgs.append((a, 1, p))
            msgs.append((b, 0, p))
        # same tick: note_off (0) before note_on (1); reattack policy for overlaps of one pitch on one channel
        msgs.sort()
        depth = defaultdict(int)
        started = {}
        now = 0
        for tk, kind, p in msgs:
            if kind == 1:
                if depth[p] > 0 and started.get(p) == tk:
                    # v3.0 (rc3): two voices strike one pitch together (a piano head shared by two stems): one
                    # note that lasts until the longer ends. rc2 wrote note_off + note_on at the same tick, a
                    # zero-length note the strict readback reported as extra
                    depth[p] += 1
                    continue
                if depth[p] > 0:
                    tr.append(mido.Message('note_off', channel=ch, note=p, velocity=0, time=tk - now)); now = tk
                depth[p] += 1
                started[p] = tk
                tr.append(mido.Message('note_on', channel=ch, note=p, velocity=VELOCITY, time=tk - now))
            else:
                depth[p] -= 1
                if depth[p] > 0:
                    continue          # another voice still holds this pitch
                tr.append(mido.Message('note_off', channel=ch, note=p, velocity=0, time=tk - now))
            now = tk
        tr.append(mido.MetaMessage('end_of_track', time=max(0, pl['end_tick'] - now)))
    if pl['count_in']:
        tr = mido.MidiTrack()
        mf.tracks.append(tr)
        tr.append(mido.MetaMessage('track_name', name='count-in', time=0))
        now = 0
        bt = pl['beat_ticks']
        for k in range(pl['count_in']):
            tr.append(mido.Message('note_on', channel=9, note=76 if k else 77, velocity=90, time=k * bt - now))
            tr.append(mido.Message('note_off', channel=9, note=76 if k else 77, velocity=0, time=bt // 4))
            now = k * bt + bt // 4
        tr.append(mido.MetaMessage('end_of_track', time=max(0, pl['end_tick'] - now)))
    mf.save(path)


def read_midi(path):
    """-> (notes [(channel, pitch, on_tick, off_tick)], problems): note_on/note_off pairs FIFO per channel+pitch;
    the drum channel (10) is read too since 2.3 (percussion parts and the count-in are compared like any note)."""
    import mido
    mf = mido.MidiFile(path)
    scale = Fr(PPQ, mf.ticks_per_beat) if mf.ticks_per_beat != PPQ else 1
    out, problems = [], []
    for tr in mf.tracks:
        now, open_ = 0, defaultdict(list)
        for msg in tr:
            now += msg.time
            if msg.type == 'note_on' and msg.velocity > 0:
                open_[(msg.channel, msg.note)].append(now)
            elif msg.type in ('note_off', 'note_on'):
                st = open_[(msg.channel, msg.note)]
                if not st:
                    problems.append(f'note_off without note_on ch{msg.channel} n{msg.note} @{now}')
                    continue
                on = st.pop(0)
                out.append((msg.channel, msg.note, int(on * scale), int(now * scale)))
        for k, v in open_.items():
            if v:
                problems.append(f'{len(v)} hanging note(s) ch{k[0]} n{k[1]}')
    return out, problems


def midi_info(path):
    """tempo map, meters, programs, volume, pan, velocities and end tick of a MIDI file"""
    import mido
    mf = mido.MidiFile(path)
    scale = Fr(PPQ, mf.ticks_per_beat) if mf.ticks_per_beat != PPQ else 1
    info = dict(tempo=[], meters=[], programs={}, volume={}, pan={}, end=0, velocities=Counter(), ppq=mf.ticks_per_beat)
    for tr in mf.tracks:
        now = 0
        for msg in tr:
            now += msg.time
            if msg.type == 'set_tempo':
                info['tempo'].append((int(now * scale), msg.tempo))
            elif msg.type == 'time_signature':
                info['meters'].append((int(now * scale), f'{msg.numerator}/{msg.denominator}'))
            elif msg.type == 'program_change':
                info['programs'][msg.channel] = msg.program
            elif msg.type == 'control_change' and msg.control in (7, 10):
                info['volume' if msg.control == 7 else 'pan'][msg.channel] = msg.value
            elif msg.type == 'note_on' and msg.velocity > 0 and msg.channel != 9:
                info['velocities'][msg.velocity] += 1
        info['end'] = max(info['end'], int(now * scale))
    return info


def reattack(expected):
    """what one channel can hold: overlapping notes of one pitch -> the later onset cuts the earlier note,
    the note sounds until the last of them ends (the writer's documented reattack policy, re-derived here)"""
    by = defaultdict(list)
    for c, p, a, b in expected:
        by[(c, p)].append((a, b))
    out, lost = [], 0
    for (c, p), iv in by.items():
        iv.sort()
        evs = sorted([(a, 1) for a, b in iv] + [(b, 0) for a, b in iv])
        depth, cur = 0, None
        for t, k in evs:
            if k == 1:
                if depth > 0:
                    out.append((c, p, cur, t)); lost += 1
                depth += 1; cur = t
            else:
                depth -= 1
                if depth == 0:
                    out.append((c, p, cur, t))
    return [x for x in out if x[3] > x[2]], lost


def compare(expected, got):
    """STRICT: multiset of (channel, pitch, on, off). Overlaps of one pitch on one channel cannot be represented
    and are first transformed by the documented reattack policy (counted as lossy). v2.1 compared onsets and
    sounding unions only, which accepted swapped durations."""
    exp, lossy = reattack(expected)
    E, G = Counter(exp), Counter(got)
    missing, extra = E - G, G - E
    return dict(expected=len(exp), got=len(got), missing=sum(missing.values()), extra=sum(extra.values()),
                lossy_overlaps=lossy, ok=not missing and not extra,
                examples=dict(missing=sorted(missing)[:5], extra=sorted(extra)[:5]))


def verify(pl, path, sc, independent=True):
    """all checks of one written file against its plan (and the independent expectation)"""
    got, rp = read_midi(path)
    info = midi_info(path)
    res = dict(file=os.path.basename(path), notes=compare(pl['expected'], got), problems=list(rp), checks={})
    ck = res['checks']
    ck['tempo'] = info['tempo'] == [tuple(x) for x in pl['tempo']]
    ck['meters'] = info['meters'] == [tuple(x) for x in pl['meters']]
    ck['programs'] = all(info['programs'].get(l['channel']) == l['program'] for l in pl['lanes'])
    ck['volume'] = all(info['volume'].get(l['channel']) == l['volume'] for l in pl['lanes'])
    ck['pan'] = all(info['pan'].get(l['channel']) == l['pan'] for l in pl['lanes'])
    ck['end_tick'] = info['end'] == pl['end_tick']
    ck['velocity'] = set(info['velocities']) <= {VELOCITY}
    ck['ppq'] = info['ppq'] == PPQ
    if independent:
        import playcheck
        ind = playcheck.expected_by_part(sc, pl)
        mine = Counter()
        for (c, p, a, b), pid in zip(pl['expected'], pl['expected_parts']):
            if pid is not None:                                  # count-in clicks are not part of the score
                mine[(pid, p, a, b)] += 1
        ck['independent'] = ind == mine
        if not ck['independent']:
            res['independent_diff'] = dict(plan_only=sorted(mine - ind)[:5], independent_only=sorted(ind - mine)[:5])
    res['ok'] = res['notes']['ok'] and not rp and all(ck.values())
    return res


# ----------------------------------------------------------------------------- audio
def find_soundfont(explicit=None):
    for p in ([explicit] if explicit else []) + ['/usr/share/sounds/sf2/FluidR3_GM.sf2', '/usr/share/soundfonts/default.sf2',
                                                  '/usr/share/sounds/sf2/default-GM.sf2', '/opt/homebrew/share/soundfonts/default.sf2']:
        if p and os.path.exists(p):
            return p
    return None


def render_audio(mid, out, soundfont=None, rate=44100, gain=0.6):
    """MIDI -> WAV (fluidsynth) -> MP3/M4A (ffmpeg). Instrument sounds (choir 'aah'), never sung words."""
    fs_ = shutil.which('fluidsynth')
    sf = find_soundfont(soundfont)
    if not fs_ or not sf:
        die('audio needs fluidsynth and a GM soundfont (apt install fluidsynth fluid-soundfont-gm)', EXIT_DEPENDENCY)
    wav = out if out.lower().endswith('.wav') else out + '.tmp.wav'
    r = subprocess.run([fs_, '-ni', '-g', str(gain), '-r', str(rate), '-F', wav, sf, mid], capture_output=True, text=True,
                       timeout=900)
    if r.returncode or not os.path.exists(wav):
        die(f'fluidsynth failed: {r.stderr[-300:]}', EXIT_BLOCKED)
    if wav != out:
        ff = shutil.which('ffmpeg')
        if not ff:
            die('ffmpeg needed for mp3/m4a (or ask for .wav)', EXIT_DEPENDENCY)
        args = ['-codec:a', 'libmp3lame', '-q:a', '3'] if out.lower().endswith('.mp3') else ['-c:a', 'aac', '-b:a', '160k']
        # v2.2: one loudness for every track (EBU R128 -18 LUFS, peaks <= -1.5 dBTP); a focus mix with the other
        # parts at volume 40 came out ~6 dB quieter than the full mix
        norm = ['-af', 'loudnorm=I=-18:TP=-1.5:LRA=11'] if os.environ.get('CSA_NO_LOUDNORM') is None else []
        r = subprocess.run([ff, '-y', '-loglevel', 'error', '-i', wav] + norm + args + [out], capture_output=True, text=True, timeout=900)
        os.remove(wav)
        if r.returncode:
            die(f'ffmpeg failed: {r.stderr[-300:]}', EXIT_BLOCKED)
    return dict(soundfont=os.path.basename(sf), fluidsynth=subprocess.run([fs_, '--version'], capture_output=True,
                                                                           text=True).stdout.splitlines()[0][:60])


# ----------------------------------------------------------------------------- CLI
def _opts(a, sc, job):
    parts = resolve_parts(sc, [x for x in a.keep.split(',') if x.strip()]) if a.keep else [p['id'] for p in sc['parts']]
    mr = None
    if a.measures:
        lo, _, hi = a.measures.partition('-')
        mr = (int(lo), int(hi or lo))
    pb = (job or {}).get('playback', {})
    swing = a.swing or pb.get('swing')
    if a.swing and pb.get('swing') and a.swing != pb['swing']:
        die('--swing differs from job.json playback.swing')
    return dict(parts=parts, mrange=mr, order=resolve_order(a.order, job), swing=swing,
                programs={resolve_parts(sc, [k])[0]: prog(v) for k, v in {**pb.get('programs', {}), **kv(a.program)}.items()},
                pans={resolve_parts(sc, [k])[0]: int(v) for k, v in kv(a.pan).items()},
                focus=resolve_parts(sc, [x for x in a.focus.split(',') if x.strip()]) if a.focus else [],
                others_volume=a.others_volume, scale=a.tempo_scale, fixed_tempo=a.tempo or None,
                count_in=a.count_in, unison=a.unison, split_voices=a.split_voices)


def _plan_divisi(job, sc):
    """the confirmed plan's answer for divided parts (plan.py: options.divisi of the midi deliverable):
    'split' = every voice part the inventory marks as divided, 'split:S,A' = those parts"""
    try:
        import plan as PL, inventory as INV
        pl = PL.load(job)
        inv = INV.load(job)
    except Exception:
        return None
    for d in (pl or {}).get('deliverables') or []:
        v = (d.get('options') or {}).get('divisi') if d.get('kind') == 'midi' else None
        if not v or v == 'written':
            continue
        if isinstance(v, str) and v.startswith('split:'):
            return v.split(':', 1)[1]
        names = [p['name'] for p in (inv or {}).get('parts', []) if p.get('divisi') and p.get('role', 'voice') == 'voice']
        have = {p['name'] for p in sc['parts']}
        return ','.join(n for n in names if n in have) or None
    return None


def build_one(sc, o, focus, others_volume=None):
    return plan(sc, o['parts'], o['programs'], focus, o['others_volume'] if others_volume is None else others_volume,
                o['pans'], o['scale'], o['fixed_tempo'],
                o['mrange'], o['count_in'], o['order'], o['swing'], o['unison'], o['split_voices'])


def cmd_build(a):
    """3.0: every output goes through release.Release (plan, gate, staging, readback, index commit, lineage)"""
    import qa, release as REL
    from common import load_job
    sc = load(a.score)
    if not a.job:
        die('--job job.json is required (3.0: outputs are released against the job\'s plan, inventory and checks)')
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    o = _opts(a, sc, job)
    sc_gate = sc
    parts_written = list(o['parts'])
    dv_spec = a.divisi or (job.get('playback') or {}).get('divisi') or _plan_divisi(job, sc)
    dv_rep, dv_probs = None, []
    if dv_spec:
        # 3.0 (rc3): divisi - each listed part is played as its sub-parts (S -> S 1 / S 2, scripts/divisi.py);
        # the release gate still runs on the written score, the files are built and read back from the split one
        import divisi as DV
        dv_ids = resolve_parts(sc, [x for x in (dv_spec if isinstance(dv_spec, list) else dv_spec.split(',')) if x.strip()])
        dv_unc = a.divisi_uncertain or (job.get('playback') or {}).get('divisi_uncertain')
        sc, dv_rep = DV.split(sc_gate, dv_ids, a.divisi_n, dv_unc)
        # 3.0.1 (P0-01): each sub-part against its own expected line, and spans the print does not decide
        dv_probs = (DV.coverage(sc_gate, sc, dv_ids) + DV.verify_lanes(sc_gate, sc, dv_ids, dv_unc)
                    + DV.verify_uncertain(dv_rep))
        subs = {pid: [q['id'] for q in sc['parts'] if q.get('divisi_of') == pid] for pid in dv_ids}
        ex = lambda lst: [q for pid in lst for q in subs.get(pid, [pid])]
        o['parts'], o['focus'] = ex(o['parts']), ex(o['focus'])
        o['programs'] = {q: v for pid, v in o['programs'].items() for q in subs.get(pid, [pid])}
        o['pans'] = {q: v for pid, v in o['pans'].items() for q in subs.get(pid, [pid])}
        o['divisi'] = dict(parts=dv_ids, n=a.divisi_n, uncertain=dv_unc)
    jobs = [(os.path.abspath(a.out), o['focus'], None)]
    mode_of = {jobs[0][0]: dict(mode='full', lane=None)}     # 3.0.1 (P0-02): what each file is, for the plan check
    def safe_(pid):
        nm = next(p['name'] for p in sc['parts'] if p['id'] == pid)
        return ''.join(ch if ch.isalnum() or ch in ' -_' else '_' for ch in nm).strip()
    if a.each:
        for pid in o['parts']:
            jobs.append((os.path.abspath(os.path.join(a.each, f'{safe_(pid)} focus.mid')), [pid], None))
            mode_of[jobs[-1][0]] = dict(mode='focus', lane=pid)
    if a.each_minus:
        # 2.3: "minus one" - every selected part except this one, which is silent (volume 0, notes kept so the
        # file still documents the whole score); singers practise their line against the rest, accompaniment included
        for pid in o['parts']:
            if music.part_role(next(p for p in sc['parts'] if p['id'] == pid)) == 'accompaniment':
                continue
            jobs.append((os.path.abspath(os.path.join(a.each_minus, f'{safe_(pid)} minus.mid')),
                         [q for q in o['parts'] if q != pid], 0))
            mode_of[jobs[-1][0]] = dict(mode='minus', lane=pid)
    opts_rec = {k: (v if not isinstance(v, tuple) else list(v)) for k, v in o.items()}
    try:
        R = REL.Release(root, job, 'midi', [p for p, _, _ in jobs], parts=parts_written, mrange=o['mrange'],
                        level=a.release, allow_draft=a.draft, extra=dict(options=opts_rec))
    except REL.ReleaseError as e:
        die(str(e))
    with R:
        gate = R.preflight(sc_gate, order=o['order'])
        for b in gate['blockers'][:12]:
            print(f'  blocker {b["code"]}: {b["message"]}')
        if not gate['ok'] and not a.draft:
            R.commit(dict(kind='midi'))
            print(f'BLOCKED: {len(gate["blockers"])} release blockers for MIDI - fix/review them, or --draft for a '
                  'clearly marked NAME.DRAFT.mid')
            sys.exit(EXIT_BLOCKED)
        results, problems = [], list(dv_probs)
        for path, fc, ov in jobs:
            pl = build_one(sc, o, fc, ov)
            cand = R.candidate(path)
            write_midi(pl, cand)
            v = verify(pl, cand, sc)
            hard = [p for p in pl['problems'] if 'rounded' not in p]
            lossy = pl['unison']['lossy_overlaps']
            ok = v['ok'] and not hard and not (lossy and a.unison != 'reattack')
            R.verified(path, ok, dict(verify=v, hard=hard))
            if not ok:
                problems.append(f'{os.path.basename(path)}: ' + '; '.join((hard + v['problems'])[:3] or ['lossy unison']))
            results.append(dict(path=path, plan=pl, verify=v, hard=hard, **mode_of.get(path, {})))
            print(f'{os.path.basename(path)}: {len(pl["expected"])} notes, {float(pl["total_quarters"]):.2f} quarters, '
                  f'strict readback {"OK" if v["notes"]["ok"] else "MISMATCH"}, checks '
                  f'{",".join(k for k, x in v["checks"].items() if not x) or "all ok"}')
            for w in pl['warnings'] + pl['problems'] + v['problems'] + pl['info']['straight_beats'][:5]:
                print('  note:', w)
        man = dict(kind='midi', checked_note=qa.checked_stamp(gate) if (gate['ok'] and a.release == 'checked') else None,
                   score=os.path.abspath(a.score), content_revision=content_revision(sc_gate),
                   divisi=(dict(o['divisi'], report=dv_rep) if dv_rep else None),
                   options=opts_rec, order=results[0]['plan']['order'] if results else None,
                   rhythm_interpretation=(f'swing rule {o["swing"]}: dotted 8th + 16th played as triplet quarter + eighth '
                                          f'({results[0]["plan"]["info"]["swung_boundaries"]} boundaries moved)'
                                          if o['swing'] else 'as written (metronomic; no rit./fermata/rubato)'),
                   outputs=[dict(file=os.path.basename(r['path']), path=os.path.relpath(r['path'], root),
                                 mode=r.get('mode'), lane=r.get('lane'),
                                 notes=len(r['plan']['expected']), parts=r['plan']['parts'],
                                 lanes=r['plan']['lanes'], verify=r['verify'], problems=r['hard'] + r['plan']['problems'],
                                 info=r['plan']['info'], unison=r['plan']['unison'], end_tick=r['plan']['end_tick'])
                            for r in results])
        res = R.commit(man, problems)
    for x in res['invalidated']:
        print(f'  outdated earlier release {x[0]} -> {x[3]}')
    for m in res['outputs']:
        print(f'  {res["status"]}: {m["path"]}')
    for p in res['problems']:
        print('  problem:', p)
    if res['record'] and res['record'].get('manifest'):
        print('manifest:', res['record']['manifest'])
    if res['status'] not in ('FINAL', 'CHECKED'):
        sys.exit(EXIT_BLOCKED)


SYNC_TOL_MS = 30


def audio_duration(path):
    ff = shutil.which('ffprobe')
    if path.lower().endswith('.wav'):
        import wave
        with wave.open(path) as w:
            return w.getnframes() / float(w.getframerate())
    if not ff:
        return None
    r = subprocess.run([ff, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def _audible_onsets(mid):
    """note-on times with a loudness weight: velocity x channel volume (CC7) x expression (CC11), squared
    volume ~ perceived level. A part at volume 0 (a 'minus' mix) or a near-silent one sounds no onsets
    (3.0 rc3: equal weights let the many note-ons of quiet parts pull the alignment onto a neighbouring beat
    - 320 / -220 ms reported for two focus mixes rendered exactly in time)"""
    import mido
    vol, expr, out, t = {}, {}, [], 0.0
    for msg in mido.MidiFile(mid):
        t += msg.time
        if msg.type == 'control_change' and msg.control == 7:
            vol[msg.channel] = msg.value
        elif msg.type == 'control_change' and msg.control == 11:
            expr[msg.channel] = msg.value
        elif msg.type == 'note_on' and msg.velocity > 0:
            w = (msg.velocity / 127) * (vol.get(msg.channel, 100) / 127) ** 2 * (expr.get(msg.channel, 127) / 127) ** 2
            out.append((t, w))
    return out


def audio_sync(mid, audio, search_ms=80, hop_ms=10, segments=4):
    """3.0 (rc3, P0-08): time alignment of a rendered track with its MIDI.
    1 start: the first audible MIDI note-on against the first audio frame above -50 dB of the loudest frame
      (2 ms frames). Coming out of silence this is unambiguous at any lag - a renderer / encoder delay or a
      shifted count-in moves it.
    2 drift: in `segments` equal parts of the piece, the audio onset strength (positive log-energy flux, 10 ms
      frames) is cross-correlated with the loudness-weighted note-on train within +-search_ms of the start lag;
      a tempo or rounding drift shows as segment lags moving away (a lag at the window edge = out of range).
    A global cross-correlation alone is not used: on a regular beat its peak can sit one subdivision off.
    Returns dict(lag_ms (start), segment_lags_ms, drift_ms, ...) or None when the audio cannot be decoded."""
    import wave, tempfile
    import numpy as np
    ons = [(t, w) for t, w in _audible_onsets(mid) if w >= 0.02]
    if not ons:
        return None
    sr = 8000
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, 'a.wav')
        if audio.lower().endswith('.wav'):
            src = audio
        else:
            ff = shutil.which('ffmpeg')
            if not ff:
                return None
            r = subprocess.run([ff, '-y', '-loglevel', 'error', '-i', audio, '-ac', '1', '-ar', str(sr), wav],
                               capture_output=True, text=True, timeout=600)
            if r.returncode:
                return None
            src = wav
        with wave.open(src) as w:
            sr = w.getframerate(); ch = w.getnchannels()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float)
            if ch > 1:
                x = x.reshape(-1, ch).mean(axis=1)
    # 1 start
    h2 = max(1, int(sr * 0.002))
    n2 = len(x) // h2
    if n2 < 2:
        return None
    e2 = (x[:n2 * h2].reshape(n2, h2) ** 2).mean(axis=1)
    if e2.max() <= 0:
        return dict(lag_ms=None, silent=True)
    first = int(np.argmax(e2 > e2.max() * 10 ** (-50 / 10))) * 2
    lag0 = int(round(first - ons[0][0] * 1000))
    # 2 drift
    # spectral flux (positive change of the log-magnitude spectrum): a legato note change in a sustained
    # voice ('choir aahs') moves energy between frequencies without raising the total, which an energy
    # flux misses (rc3: focus mixes of the sung parts gave segment lags of +-80 ms with energy flux)
    hop = max(1, int(sr * hop_ms / 1000))
    nfft = 512
    n = max(0, (len(x) - nfft) // hop + 1)
    if n < 2:
        return None
    win = np.hanning(nfft)
    idx = np.arange(nfft)[None, :] + hop * np.arange(n)[:, None]
    flux = np.zeros(n)
    for c0 in range(0, n, 4096):
        sl = idx[c0:c0 + 4097]
        S_ = np.log1p(np.abs(np.fft.rfft(x[sl] * win, axis=1)) / 100.0)
        d = np.maximum(0, np.diff(S_, axis=0)).sum(axis=1)
        flux[c0 + 1:c0 + 1 + len(d)] = d[:max(0, n - c0 - 1)]
    flux = np.roll(flux, int(round(nfft / 2 / hop)))      # frame k covers k*hop .. k*hop+nfft: centre it
    R = int(search_ms / hop_ms); L0 = int(round(lag0 / hop_ms))
    t_end = ons[-1][0]
    seg = []
    for s_ in range(segments):
        a_, b_ = t_end * s_ / segments, t_end * (s_ + 1) / segments + 1e-9
        imp = np.zeros(n)
        for t, w in ons:
            k = int(round(t * 1000 / hop_ms))
            if a_ <= t < b_ and 0 <= k < n:
                imp[k] += w
        if imp.sum() == 0:
            continue
        def corr(L):
            if L >= 0:
                return float(np.dot(imp[:n - L], flux[L:]))
            return float(np.dot(imp[-L:], flux[:n + L]))
        best = max(range(L0 - R, L0 + R + 1), key=lambda L: (corr(L), -abs(L - L0)))
        seg.append(best * hop_ms)
    dev = sorted(abs(v - lag0) for v in seg)
    # drift = the SECOND largest segment deviation: one segment of long-held chords can be ambiguous, a real
    # tempo drift moves every later segment
    drift = dev[-2] if len(dev) >= 2 else (dev[-1] if dev else 0)
    return dict(lag_ms=lag0, segment_lags_ms=seg, drift_ms=drift, search_ms=search_ms, hop_ms=hop_ms,
                at_edge=sum(d >= search_ms for d in dev) >= 2)


def cmd_audio(a):
    """3.0 (P0-08): audio is derived from a committed MIDI release; its level is never above the MIDI's, and it
    goes STALE with it. Readback: decodable, duration = MIDI length (+ reverb tail <= 4 s)."""
    import release as REL, mido
    from common import load_job
    if not a.job:
        die('--job job.json is required (audio is released from a committed MIDI release)')
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    ix = REL.load_index(root)
    src = REL.source_record(root, ix, a.mid)
    lvl = a.release if a.release != 'auto' else ((src or {}).get('level', 'FINAL').lower()
                                                  if (src or {}).get('level') in ('FINAL', 'CHECKED') else 'final')
    sf = find_soundfont(a.soundfont or None)
    try:
        R = REL.Release(root, job, 'audio', [os.path.abspath(a.out)], level=lvl, allow_draft=a.draft,
                        derived_from=os.path.abspath(a.mid), extra=dict(soundfont=sf) if sf else None, kind='audio')
    except REL.ReleaseError as e:
        die(str(e))
    with R:
        gate = R.preflight(None)
        for b in gate['blockers']:
            print(f'  blocker {b["code"]}: {b["message"]}')
        if not gate['ok'] and not a.draft:
            R.commit(dict(kind='audio'))
            print('BLOCKED: audio is made only from a current committed MIDI release of at least the same level')
            sys.exit(EXIT_BLOCKED)
        cand = R.candidate(a.out)
        info = render_audio(a.mid, cand, sf)
        want = mido.MidiFile(a.mid).length
        got = audio_duration(cand)
        dur_ok = got is not None and want - 0.25 <= got <= want + 4.0
        sync = audio_sync(a.mid, cand)
        sync_ok = (sync is not None and sync.get('lag_ms') is not None and abs(sync['lag_ms']) <= SYNC_TOL_MS
                   and sync['drift_ms'] <= SYNC_TOL_MS and not sync['at_edge'])
        ok = dur_ok and sync_ok
        R.verified(a.out, ok, dict(midi_seconds=want, audio_seconds=got, sync=sync))
        probs = ([] if dur_ok else [f'duration {got} s vs MIDI {want:.2f} s']) + \
                ([] if sync_ok else [f'audio not in time with its MIDI: start lag {sync and sync.get("lag_ms")} ms, '
                                     f'segment lags {sync and sync.get("segment_lags_ms")} ms '
                                     f'(tolerance {SYNC_TOL_MS} ms)'])
        if sync:
            print(f'  sync: start lag {sync.get("lag_ms")} ms, segment lags {sync.get("segment_lags_ms")} ms '
                  f'(drift {sync.get("drift_ms")} ms)')
        res = R.commit(dict(kind='audio', source_midi=os.path.relpath(os.path.abspath(a.mid), root), render=info,
                            midi_seconds=want, audio_seconds=got, sync=sync), probs)
    for m in res['outputs']:
        print(f'  {res["status"]}: {m["path"]}')
    if res['status'] not in ('FINAL', 'CHECKED'):
        sys.exit(EXIT_BLOCKED)


def cmd_verify(a):
    sc = load(a.score)
    job = json.load(open(a.job)) if a.job else None
    o = _opts(a, sc, job)
    dv_spec = a.divisi or ((job or {}).get('playback') or {}).get('divisi')
    if dv_spec:
        import divisi as DV
        ids = resolve_parts(sc, [x for x in (dv_spec if isinstance(dv_spec, list) else dv_spec.split(',')) if x.strip()])
        sc, _ = DV.split(sc, ids, a.divisi_n, a.divisi_uncertain or ((job or {}).get('playback') or {}).get('divisi_uncertain'))
        subs = {pid: [q['id'] for q in sc['parts'] if q.get('divisi_of') == pid] for pid in ids}
        o['parts'] = [q for pid in o['parts'] for q in subs.get(pid, [pid])]
        o['focus'] = [q for pid in o['focus'] for q in subs.get(pid, [pid])]
    pl = build_one(sc, o, o['focus'])
    v = verify(pl, a.out, sc)
    print(json.dumps(v, indent=1, default=str))
    sys.exit(0 if v['ok'] else EXIT_BLOCKED)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('parts'); p.add_argument('score')
    for name in ('build', 'verify'):
        p = sp.add_parser(name); p.add_argument('score'); p.add_argument('out')
        p.add_argument('--job', default='', help='job.json: playback.order / playback.swing / playback.programs')
        p.add_argument('--keep', default=''); p.add_argument('--program', default=''); p.add_argument('--focus', default='')
        p.add_argument('--others-volume', type=int, default=45); p.add_argument('--pan', default='')
        p.add_argument('--tempo-scale', type=float, default=1.0); p.add_argument('--tempo', type=float, default=0)
        p.add_argument('--measures', default=''); p.add_argument('--count-in', type=int, default=0,
                                                                help='beats of the first meter (6/8: dotted quarters)')
        p.add_argument('--order', default='', help='explicit playback order "0-7,0-3,8-20" (measure indices)')
        p.add_argument('--swing', default='', help='printed rhythm rule to apply: dotted8')
        p.add_argument('--each', default='', help='also write one focus mix per part into this folder')
        p.add_argument('--each-minus', default='', help='also write one "minus one" mix per sung part (that part '
                       'silent, everything else - accompaniment included - at full volume) into this folder')
        p.add_argument('--unison', default='split', choices=['split', 'reattack'])
        p.add_argument('--split-voices', action='store_true', help='one channel per voice for every part')
        p.add_argument('--divisi', default='', help='parts played as their divisi sub-parts (S -> S 1 / S 2; '
                       'scripts/divisi.py, references/divisi.md); also job.json playback.divisi')
        p.add_argument('--divisi-n', type=int, default=2, help='sub-parts per divided part')
        p.add_argument('--divisi-uncertain', default=None, choices=['unison', 'rest'],
                       help='3.0.1: where a voice sings alone and the other voice prints nothing, do both sub-parts '
                       'sing it (unison) or does the other rest? Without an answer such spans block the release; '
                       'also job.json playback.divisi_uncertain')
        p.add_argument('--draft', action='store_true', help='write NAME.DRAFT.mid when a release gate fails')
        p.add_argument('--release', default='final', choices=['final', 'checked'],
                       help='checked (2.3): risk bars + a random sample reviewed (check.py sample) -> NAME.CHECKED.mid')
        p.add_argument('--allow-invalid', dest='draft', action='store_true', help=argparse.SUPPRESS)
        p.add_argument('--manifest', default='')
    p = sp.add_parser('audio'); p.add_argument('mid'); p.add_argument('out'); p.add_argument('--soundfont', default='')
    p.add_argument('--job', default=''); p.add_argument('--draft', action='store_true')
    p.add_argument('--release', default='auto', choices=['auto', 'final', 'checked'],
                   help='auto: the level of the MIDI release it is rendered from (never higher)')
    a = ap.parse_args()
    if a.cmd == 'audio':
        cmd_audio(a)
        return
    if a.cmd == 'parts':
        sc = load(a.score)
        for p in sc['parts']:
            ps = [music.midi_number(n['step'], n['octave'], n['alter']) for e in sc['events'] if e['part'] == p['id']
                  for n in e['notes']]
            print(f"{p['id']:5s} {p['name']:20s} staves={p['staves']} notes={len(ps)} "
                  f"range={min(ps) if ps else '-'}-{max(ps) if ps else '-'} (MIDI numbers)")
        return
    if a.cmd == 'build':
        cmd_build(a)
    else:
        cmd_verify(a)


if __name__ == '__main__':
    main()
