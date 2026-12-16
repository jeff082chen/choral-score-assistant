#!/usr/bin/env python3
"""List every bar whose reading the pipeline could not settle with good evidence, for review by a person or by an
outside model. Deterministic: it decides nothing, it only reports what the fusion already recorded.

usage: review.py JOB_DIR [--include single] [--pages DIR]

Written to JOB_DIR/out/review/: review.json (machine-readable), review.html (the same for a person, opens offline)
and images/<id>.png. Each item carries where the bar is (page, system, staff, part, bar number), why it is listed,
the reading that was kept, the reading of each engine, and the image of the bar, so that the reviewer never has to
trust the pipeline's word. Nothing in the practice material is changed by this step.

Reasons, strongest first:
  missing          no engine read the bar: the bar is empty in the output
  single-invalid   one engine read it and the reading does not fill the bar
  prior            the engines differ, no rule decided, the default engine was taken
  model            the engines differ, a local model picked one reading (or said neither is right)
  vote             the engines differ, a third engine decided
  single           only one engine read the bar (listed with --include single)
  grace            a grace note stands on the word of homr and the local model (the bar itself may be settled)
Bars decided by agreement or by a length or doubling rule are not listed.
"""
import argparse, html, json, os
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
from bar_text import text
from page_image import crop_of
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402

WHY = {'missing': 'no engine read this bar; it is empty in the output',
       'single-invalid': 'only one engine read this bar and its reading does not fill the bar',
       'prior': 'the two engines differ and no rule decided; the default engine was kept',
       'model': 'the two engines differ; a local model chose between them',
       'vote': 'the two engines differ; a third engine decided',
       'single': 'only one engine read this bar',
       'grace': 'a grace note that homr alone read and the local model saw in the picture (arbitrate.grace_notes)',
       'hand': 'notes of this bar were written by hand in an answer: they are the user\'s, not read from the page',
       'unseen': 'the local model was to look at this place but no picture of it could be cut from the page; the rules\' choice stands'}
ORDER = list(WHY)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('--include', default=''); ap.add_argument('--pages')
    a = ap.parse_args()
    import cv2
    work = os.path.join(a.job_dir, 'work')
    fused = json.load(open(os.path.join(work, 'fused.json'))); vj = json.load(open(os.path.join(work, 'voices.json')))
    want = {'missing', 'single-invalid', 'prior', 'model', 'vote'} | set(filter(None, a.include.split(',')))
    arb = {}
    p = os.path.join(work, 'arbitration.jsonl')
    if os.path.exists(p):
        for line in open(p):
            try:
                r = json.loads(line)
                arb[r.get('id')] = r      # the last answer for a bar wins
            except ValueError:
                pass
    pdir = a.pages or os.path.join(work, 'pages')
    out = os.path.join(a.job_dir, 'out', 'review'); os.makedirs(os.path.join(out, 'images'), exist_ok=True)
    items, pages, bar0 = [], {}, 0
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            sv = vj['systems'][si]['staves'][k]
            for c, b in enumerate(st['bars']):
                status = b.get('status') or ('missing' if not BAR.adopted(b) and BAR.reading(b, 'audiveris') is None and BAR.reading(b, 'homr') is None else None)
                hand = [x for x in sv.get('edits') or [] if x.get('col') == c]
                if status not in want:
                    if hand:
                        status = 'hand'
                    elif any(e.get('grace_mark') == 'seen' for e in BAR.adopted(b) or []):
                        status = 'grace'
                    elif b.get('not_arbitrated'):
                        status = 'unseen'
                    else:
                        continue
                L = F(b['L']) if b.get('L') else None
                clef = st['clef'] or ['G', 2, 0]
                iid = f'p{s["page"]}.s{s["system"]}.st{k}.b{c}'
                it = dict(id=iid, page=s['page'], system=s['system'] + 1, staff=k + 1, bar_in_system=c + 1, bar=bar0 + c + 1,
                          role=sv['role'], part='/'.join(sv['voices']) or None, reason=status, why=WHY[status],
                          clef='bass' if clef[0] == 'F' else 'treble, sounding an octave lower' if st.get('shift') == -1 else 'treble',
                          key_fifths=b.get('key', st.get('key')) or 0, time=f'{L.numerator}/{4 * L.denominator}' if L else None,
                          kept=text(BAR.adopted(b)), kept_from=b.get('source'),
                          readings={'audiveris': text(BAR.reading(b, 'audiveris')) if BAR.reading(b, 'audiveris') is not None else None,
                                    'homr': text(BAR.reading(b, 'homr')) if BAR.reading(b, 'homr') is not None else None},
                          verdict=None, correction=None)
                if hand:        # what the user wrote: the kept reading above is the page's, before these
                    it['by_hand'] = [dict(op=x['op'], at_beat=str(F(x['onset']) + 1), notes=x.get('pitches'), length=x.get('dur')) for x in hand]
                seen = [e for e in BAR.adopted(b) or [] if e.get('grace_mark') == 'seen']
                if seen:        # which grace notes, before which note: the text of the reading does not show them
                    acc = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}
                    name = lambda p: f'{p[0]}{acc.get(int(p[1]), "")}{p[2]}'
                    it['grace_notes'] = [dict(before=name(e['pitches'][0]), at_beat=str(F(e['onset']) + 1), grace=[name(p) for p in e['grace']])
                                         for e in seen]
                    it['why'] += '; grace notes the local model saw: ' + ', '.join(
                        f'{" ".join(x["grace"])} before {x["before"]} (beat {x["at_beat"]})' for x in it['grace_notes'])
                if b.get('not_arbitrated'):      # page_image.crop_of: why the model was not shown it
                    it['not_arbitrated'] = b['not_arbitrated']
                    if status != 'unseen':
                        it['why'] += '; the local model was not shown it: ' + b['not_arbitrated']
                r = arb.get(iid) if status == 'model' else None
                if r:
                    it['model'] = {x: r[x] for x in ('model', 'choice', 'seconds', 'error') if x in r}
                if s['page'] not in pages:
                    # the page as the staves were measured on it: straightened where staves.py did that
                    f = next((os.path.join(d, n) for d in ([] if a.pages else [os.path.join(work, 'rect')]) + [pdir]
                              for n in (f'p-{s["page"]:03d}.png', f'p-{s["page"]:02d}.png', f'p-{s["page"]}.png')
                              if os.path.exists(os.path.join(d, n))), None)
                    pages[s['page']] = cv2.imread(f, 0) if f else None
                g = pages[s['page']]
                sp = st['spacing']
                crop, _ = crop_of(g, lambda: (st['top'] - 4.5 * sp, st['bottom'] + 4.5 * sp,
                                              s['extents'][c][0] - 3 * sp, s['extents'][c][1] + 3 * sp))
                if crop is not None:           # a bar the engines placed off the page has no picture
                    kk = 1200 / max(crop.shape)
                    if kk < 1:
                        crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
                    it['image'] = f'images/{iid}.png'
                    cv2.imwrite(os.path.join(out, it['image']), crop)
                items.append(it)
        bar0 += s['ncol']
    notes = [dict(page=s['page'], system=s['system'] + 1, note=c) for s in fused['systems'] for c in (s.get('conflicts') or [])]
    items.sort(key=lambda i: (ORDER.index(i['reason']), i['bar'], i['staff']))
    total = sum(len(st['bars']) for s in fused['systems'] for st in s['staves'])
    dump_atomic(dict(bars_total=total, listed=len(items), system_notes=notes, items=items),
                os.path.join(out, 'review.json'), ensure_ascii=False, indent=1, default=str)
    e = html.escape
    rows = []
    for i in items:
        m = i.get('model')
        rows.append(f'<section><h3>{e(i["reason"])}: page {i["page"]}, system {i["system"]}, staff {i["staff"]}'
                    f'{" (" + e(i["part"]) + ")" if i["part"] else ""}, bar {i["bar"]}</h3><p>{e(i["why"])}</p>'
                    + (f'<img src="{e(i["image"])}">' if i.get('image') else '<p>(no page image)</p>')
                    + f'<table><tr><th>kept ({e(str(i["kept_from"]))})</th><td>{e(i["kept"])}</td></tr>'
                    + ''.join(f'<tr><th>{n}</th><td>{e(v) if v is not None else "did not read this bar"}</td></tr>' for n, v in i['readings'].items())
                    + (f'<tr><th>model</th><td>{e(json.dumps(m, ensure_ascii=False))}</td></tr>' if m else '')
                    + f'</table><p class="m">{e(i["clef"])} clef, key {i["key_fifths"]:+d} fifths, bar length {e(str(i["time"]))}; pitches are sounding pitches</p></section>')
    open(os.path.join(out, 'review.html'), 'w').write(
        '<!doctype html><meta charset="utf-8"><title>Bars to review</title><style>body{font:15px/1.5 sans-serif;max-width:60em;margin:2em auto;padding:0 1em}'
        'img{max-width:100%;border:1px solid #ccc}th{text-align:left;padding-right:1em;vertical-align:top;white-space:nowrap}section{border-top:1px solid #ccc;margin-top:1.5em}.m{color:#555}</style>'
        f'<h1>Bars to review</h1><p>{len(items)} of {total} staff-bars are listed. The practice material uses the kept reading of each.</p>'
        + (('<h2>Notes on whole systems</h2><ul>' + ''.join(f'<li>page {n["page"]}, system {n["system"]}: {e(str(n["note"]))}</li>' for n in notes) + '</ul>') if notes else '')
        + ''.join(rows))
    import collections
    print(out, len(items), 'of', total, dict(collections.Counter(i['reason'] for i in items)), len(notes), 'system notes')


if __name__ == '__main__':
    main()
