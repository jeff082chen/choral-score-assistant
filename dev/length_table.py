"""The length table: where a length rule changed a bar's length in the test scores 001-121, the length it gave then
(current_output) and the length the page has (correct_on_page, read bar by bar from the page; 'no answer' where the
page has no time signature and no two bars alike).

    python dev/length_table.py OUT...      (snapshot folders or job work folders holding fused.json and decisions.json)

Two reports, kept apart:
  1. the table test: every place whose output is no longer current_output (a change of lengths while the code is
     reworked; should be none until a length rule is meant to change), exit status 1 if any;
  2. per rule, how often the length it gave is the one on the page, and the places where it is not: the list of
     the length rules' mistakes. Read it knowing what it measures: the table holds only the places where a rule
     changed a length, so it measures how often a rule is right when it acts, not the places it should have acted
     and did not. A rule's harm is where the length before it was the page's: net gain = put right - put wrong."""
import collections, csv, json, os, sys
from fractions import Fraction as F

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tables', 'lengths_001_121.tsv')
NONE = ('', 'None', '無')


def length(x):
    return None if x in NONE else F(x)


def made(folder):
    """{(page, system, col, rule): length after} from the decisions beside the fused reading"""
    p = os.path.join(folder, 'decisions.json')
    if not os.path.exists(p):
        p = os.path.join(folder, 'work', 'decisions.json')
    out = {}
    for r in json.load(open(p))['decisions']:
        if r['field'] in ('length', 'usual'):
            a = r['at']
            out[a.get('page'), a.get('system'), a.get('col'), r['rule']] = length(str(r['after']))
    return out


def main(folders):
    rows = list(csv.DictReader(open(TABLE, encoding='utf-8'), delimiter='\t'))
    by_name = {os.path.basename(f.rstrip('/')): f for f in folders}
    seen = {}
    changed, tally, wrong = [], collections.defaultdict(collections.Counter), []
    for r in rows:
        f = by_name.get(r['job'])
        if f is None:
            continue
        if f not in seen:
            seen[f] = made(f)
        key = (int(r['page']), int(r['system']), int(r['col']) if r['col'] else None, r['rule'])
        now = seen[f].get(key)
        if now != length(r['current_output']):
            changed.append((r['job'], key, r['current_output'], now))
        page, before = r['correct_on_page'].strip(), length(r['before'])
        if page in NONE:
            tally[r['rule']]['no answer'] += 1
        elif length(page) == now:
            tally[r['rule']]['put right'] += 1
        else:
            tally[r['rule']]['put wrong' if length(page) == before else 'still wrong'] += 1
            wrong.append((r['job'], key, before, now, page))
    print(f'1. table test: {len(changed)} of {sum(r["job"] in by_name for r in rows)} places changed')
    for x in changed:
        print('   ', *x)
    print('2. the length rules against the page, where they changed a length (not where they should have and did not)')
    print('    rule                    put right  put wrong (was right)  still wrong  no answer  net')
    for rule, t in sorted(tally.items()):
        print(f'    {rule:24}{t["put right"]:9}{t["put wrong"]:22}{t["still wrong"]:13}{t["no answer"]:11}{t["put right"] - t["put wrong"]:5}')
    for x in wrong:
        print('    wrong:', *x)
    return 1 if changed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
