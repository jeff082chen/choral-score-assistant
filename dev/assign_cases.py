#!/usr/bin/env python3
"""Cases for tests/test_assign_cases.py from scores already read: what voices.assign was given, cut down to what it
looks at, and what it answered.

  assign_cases.py SNAPSHOT_DIR OUT.json      SNAPSHOT_DIR: what dev/snapshot.py make wrote (one folder per job)

A case holds no music: of every staff the spacing, of every bar the moments notes begin and how many begin together,
and of the text only the count of words under a staff and the name read before it. A job is left out, and said so,
when assign answers otherwise on the cut-down input than on the whole (then the cut is wrong, not the job) or when
the user's answers changed the staves (the snapshot then no longer shows what assign alone answered).
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))


def cut(fused, voices):
    systems = [dict(page=s['page'], system=s['system'], extents=s.get('extents'),
                    staves=[dict(spacing=st.get('spacing'),
                                 bars=[dict(events=[dict(onset=e['onset'], pitches=[0] * len(e['pitches'])) for e in b.get('events') or []])
                                       for b in st['bars']]) for st in s['staves']]) for s in fused['systems']]
    info = [dict(staves=[{k: r[k] for k in ('lyrics', 'label', 'clef', 'kind')} for r in v['evidence']['staves']])
            for v in voices['systems']]
    return dict(systems=systems), info


def main():
    import voices as V
    snap, out = sys.argv[1], sys.argv[2]
    cases = []
    for name in sorted(os.listdir(snap)):
        fp, vp = (os.path.join(snap, name, f) for f in ('fused.json', 'voices.json'))
        if not (os.path.exists(fp) and os.path.exists(vp)):
            continue
        fused, voices = json.load(open(fp)), json.load(open(vp))
        small, info = cut(fused, voices)
        rows, names, flags = V.assign(small, json.loads(json.dumps(info)))
        if rows != [v['staves'] for v in voices['systems']] or names != voices['voices']:
            print(f'{name}: left out (the cut-down input is answered otherwise, or the user changed the staves)')
            continue
        cases.append(dict(name=name.split('-')[0], systems=small['systems'], info=info, rows=rows, voices=names,
                          flags=[f['note'] for f in flags]))
        print(f'{name}: {len(rows)} systems, voices {names}')
    json.dump(cases, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'{len(cases)} cases -> {out}')


if __name__ == '__main__':
    main()
