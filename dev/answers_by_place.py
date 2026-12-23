"""Write the old answers about who is on which staff (answers.json "layouts", "staves", "bars") as "systems", the form
the pipeline reads now: system by system, by place (a one-off step)

    python dev/answers_by_place.py JOB.json WORK [--out NEW_answers.json]

WORK is the work folder of a run of fuse.py and voices.py on the job without those three keys: its systems.json has every
system with the layout the program read, its voices.json those of the piece. An answer for a layout becomes one for each
system read like it, with that reading ("every"); one for a staff takes its place in its system; one from a bar on becomes a
change of every staff to the end of the system. Printed: what each old answer became. An answer that finds no system, or whose
number of names is not the number of staves, was not used by the old program either: it is printed and left out. The job's own
file is not changed.
"""
import argparse, json, os, sys

OLD = ('layouts', 'staves', 'bars')


def convert(answers, shapes, reads):
    """shapes: work/systems.json; reads: {slot: the layout as voices.py read it} -> (the new answers, [what was done], [what found no place])"""
    names = lambda v: [str(x) for x in v] if isinstance(v, (list, tuple)) else str(v).split()
    new, done, lost = {}, [], []
    of = {s: reads.get(s, g['read']) for s, g in shapes.items()}
    for key, v in (answers.get('layouts') or {}).items():
        at = [s for s in shapes if of[s] == key]
        fit = [s for s in at if len(names(v)) == len(shapes[s]['staves'])]
        for s in fit:
            new[s] = dict(staves=names(v), every=key)
        (done if fit else lost).append(f'layout "{key}" -> {", ".join(fit) or f"no system ({len(at)} with that layout and another number of staves)"}')
    for place, t in (answers.get('staves') or {}).items():
        s, _, k = place.rpartition('.st'); k = int(k)
        if s not in shapes or k >= len(shapes[s]['staves']):
            lost.append(f'staff {place}: not there'); continue
        here = new.setdefault(s, {}); here.pop('every', None)
        row = here.setdefault('staves', [None] * len(shapes[s]['staves'])); row[k] = t; done.append(f'staff {place} -> {t}')
    for place, v in (answers.get('bars') or {}).items():
        s, _, b = place.rpartition('.b')
        if s not in shapes or len(names(v)) != len(shapes[s]['staves']):
            lost.append(f'from bar {place}: not there, or another number of staves'); continue
        new.setdefault(s, {}).setdefault('changes', []).extend({'staff': k, 'from': f'b{b}', 'voices': t} for k, t in enumerate(names(v)))
        done.append(f'from bar {place} -> {" | ".join(names(v))}')
    return {**{k: v for k, v in answers.items() if k not in OLD}, **({'systems': new} if new else {})}, done, lost


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('work'); ap.add_argument('--out')
    a = ap.parse_args()
    answers = json.load(open(os.path.join(os.path.dirname(os.path.abspath(a.job)), 'answers.json')))
    shapes = json.load(open(os.path.join(a.work, 'systems.json')))
    reads = {f'p{v["page"]}.s{v["system"]}': v['layout_read'] for v in json.load(open(os.path.join(a.work, 'voices.json')))['systems']}
    for s, r in reads.items():
        if r != shapes[s]['read']:
            print(f'{s}: fuse.py reads "{shapes[s]["read"]}", voices.py "{r}"')
    new, done, lost = convert(answers, shapes, reads)
    print('\n'.join(done + [f'NO PLACE: {x}' for x in lost]))
    text = json.dumps(new, ensure_ascii=False, indent=1) + '\n'
    if a.out:
        open(a.out, 'w').write(text)
    else:
        print(text)


if __name__ == '__main__':
    main()
