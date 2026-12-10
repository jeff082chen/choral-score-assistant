#!/usr/bin/env python3
"""Cut a finished job into one image per staff line, with the reading the pipeline kept for every bar: the material
for a complete review (every staff, every bar) by an outside reader. No reference is used.

usage: build_lines.py JOB_DIR OUT_DIR [--group 40]

OUT_DIR/lines/<id>.png (id = p{page}.s{system}.st{staff}; red numbers mark where each bar starts), OUT_DIR/lines.json,
and OUT_DIR/groupN.txt: the same readings as text, --group staff lines per file, one file per reviewer.
OUT_DIR holds copyrighted material when the score is: keep it out of git.
"""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_review import text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('out'); ap.add_argument('--group', type=int, default=40)
    a = ap.parse_args()
    import cv2
    work = os.path.join(a.job_dir, 'work')
    fused = json.load(open(os.path.join(work, 'fused.json'))); vj = json.load(open(os.path.join(work, 'voices.json')))
    os.makedirs(os.path.join(a.out, 'lines'), exist_ok=True)
    pages, bar0, out = {}, 0, []
    for si, s in enumerate(fused['systems']):
        if s['page'] not in pages:
            pages[s['page']] = cv2.imread(os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'), 0)
        g = pages[s['page']]
        for k, st in enumerate(s['staves']):
            sv = vj['systems'][si]['staves'][k]; sp = st['spacing']
            y0 = int(max(0, st['top'] - 5 * sp)); x0 = int(max(0, s['extents'][0][0] - 6 * sp))
            crop = cv2.cvtColor(g[y0:int(st['bottom'] + 5 * sp), x0:int(s['extents'][-1][1] + sp)], cv2.COLOR_GRAY2BGR)
            kk = 2000 / crop.shape[1]
            if kk < 1:
                crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
            for c, (xa, xb) in enumerate(s['extents']):
                cv2.putText(crop, str(bar0 + c + 1), (int((xa - x0) * min(kk, 1) + 4), 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            iid = f'p{s["page"]}.s{s["system"]}.st{k}'
            cv2.imwrite(os.path.join(a.out, 'lines', iid + '.png'), crop)
            clef = st['clef'] or ['G', 2, 0]
            out.append(dict(id=iid, image=f'lines/{iid}.png', role=sv['role'], voices=sv['voices'],
                            clef='bass' if clef[0] == 'F' else 'treble sounding an octave lower' if st.get('shift') == -1 else 'treble',
                            key_fifths=st.get('key'),
                            bars=[dict(bar=bar0 + c + 1, key_fifths=b.get('key'), length_quarters=str(b.get('L')), status=b.get('status'),
                                       reading=text(b.get('events'))) for c, b in enumerate(st['bars'])]))
        bar0 += s['ncol']
    json.dump(out, open(os.path.join(a.out, 'lines.json'), 'w'), ensure_ascii=False, indent=1)
    for gi in range(0, len(out), a.group):
        with open(os.path.join(a.out, f'group{gi // a.group}.txt'), 'w') as f:
            for r in out[gi:gi + a.group]:
                f.write(f"\n### {r['id']}  image {r['image']}  | {r['role']} {'/'.join(r['voices'])} | clef: {r['clef']} | key_fifths {r['key_fifths']}\n")
                for b in r['bars']:
                    f.write(f"  bar {b['bar']}" + (f" (key_fifths {b['key_fifths']} from here)" if b['key_fifths'] is not None else '') + f": {b['reading']}\n")
    print(a.out, len(out), 'staff lines,', sum(len(r['bars']) for r in out), 'staff-bars,', (len(out) - 1) // a.group + 1, 'groups')


if __name__ == '__main__':
    main()
