"""Write the joins of an answers.json in the old form ("p5.g0": the group of staves counted from 0 down page 5, one
system with the group under it) as the staves they join ("p5.st0-5"), the form fuse.py reads now (a one-off step)

    python dev/joins_to_staves.py --src CHECKOUT JOB.json [--out NEW_answers.json]

A group was counted among the groups of staves fuse.py found on the page: which staves "p5.g0" means depends on the
code that found them. CHECKOUT is a checkout of the commit under which the answers were given (git worktree add
--detach DIR COMMIT); its pipeline finds the groups of each page again (group_systems, staff-from-engine,
join-groups, as its fuse_page does) from the job's work/, with the Audiveris reading of the main fusion (the systems
answer.py showed). Each old join becomes the staves from the first of the
upper group to the last of the lower one, numbered as work/staves.json has them (from 0 down the page). Joins
already in the new form are kept. Printed: each join as it was and as it is written. The new answers.json goes to
--out (to the screen without it): the job's own is not changed. Exit code 1, writing nothing, when a join does not
name a group the page has under that code.
"""
import argparse, json, os, re, sys


def convert(joins, groups_of, number_of):
    """joins: answers.json "joins"; groups_of(page) -> the groups of staves of the page (lists of indices into its
    staves) as fuse_page had them before the user's joins; number_of(page) -> {index: the staff's place in
    staves.json, or None for one an engine added} -> ([new joins], [(old, new)], [error])"""
    new, done, bad = [], [], []
    for j in joins:
        m = re.fullmatch(r'p(\d+)\.g(\d+)', str(j))
        if not m:
            new.append(j)
            continue
        page, g = int(m.group(1)), int(m.group(2))
        groups = groups_of(page)
        if not 0 <= g < len(groups) - 1:
            bad.append(f'{j}: page {page} has {len(groups)} groups of staves under this code')
            continue
        k = [number_of(page)[i] for i in groups[g] + groups[g + 1] if number_of(page)[i] is not None]
        if not k:
            bad.append(f'{j}: none of its staves is one the image detector found')
            continue
        new.append(f'p{page}.st{k[0]}-{k[-1]}'); done.append((j, new[-1]))
    return sorted(set(new)), done, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--src', required=True, help='a checkout of the commit the answers were given under')
    ap.add_argument('job'); ap.add_argument('--out')
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(os.path.abspath(a.src), 'pipeline'))
    import glob
    import cv2
    import fuse, readings, rules
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    # the reading of the main fusion, as fuse.main takes it: the one answer.py showed the systems of
    have = [v for v in ('-rect', '', '-heads') if glob.glob(os.path.join(work, 'omr', 'audiveris' + v, 'p-*', '*.mxl'))] or ['']
    readings.AUD_VARIANT = have[0] if rules.on('second-reading') else ([v for v in have if v == ''] or have[:1])[0]
    path = os.path.join(os.path.dirname(os.path.abspath(a.job)), 'answers.json')
    answers = json.load(open(path)) if os.path.exists(path) else {}
    staves_all = json.load(open(os.path.join(work, 'staves.json')))
    found = {}

    def page_of(page):
        if page not in found:
            image = staves_all.get(str(page)) or []
            staves, _ = fuse.with_engine_staves(image, fuse.audiveris_staves(work, page))
            rect = os.path.join(work, 'rect', f'p-{page:03d}.png')
            img = cv2.imread(rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{page:03d}.png'), 0)
            groups, binimg = fuse.group_systems(img, staves) if image else ([], None)
            merged = fuse.joined_groups(groups, staves, binimg)[0] if groups else []
            place = {id(x): k for k, x in enumerate(image)}
            found[page] = (merged, {j: place.get(id(x)) for j, x in enumerate(staves)})
        return found[page]
    new, done, bad = convert(answers.get('joins') or [], lambda p: page_of(p)[0], lambda p: page_of(p)[1])
    for old, n in done:
        print(f'{old} -> {n}')
    if bad:
        print('\n'.join(bad), file=sys.stderr)
        sys.exit(1)
    out = dict(answers, joins=new) if answers.get('joins') else answers
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        open(a.out, 'w').write(text + '\n')
    else:
        print(text)


if __name__ == '__main__':
    main()
