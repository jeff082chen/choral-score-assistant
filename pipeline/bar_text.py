"""One bar's reading as one line of text (for the review list and for readers outside the pipeline). Moved from
benchmarks/suite/build_review.py, which now takes it from here; the code is as it was there.
"""
from fractions import Fraction as F

NAMES = {F(4): 'whole', F(2): 'half', F(1): 'quarter', F(1, 2): 'eighth', F(1, 4): '16th', F(1, 8): '32nd'}
ACC = {-2: 'bb', -1: 'b', 0: '', 1: '#', 2: '##'}


def dur_name(d):
    d = F(d)
    best = None
    for base, n in NAMES.items():
        for mul, dots in ((F(1), ''), (F(3, 2), ' dotted'), (F(7, 4), ' double-dotted')):
            for k, t in ((F(1), ''), (F(2, 3), ' (triplet)')):
                if d == base * mul * k:
                    c = (bool(t), len(dots), f'{n}{dots}{t}')
                    best = c if best is None or c < best else best
    return best[2] if best else f'{d} quarters'


def text(events):
    out = []
    evs = events or []
    end, multi = F(0), False
    for e in evs:      # more than one voice in the bar: say where each event starts
        multi |= F(e['onset']) < end; end = max(end, F(e['onset']) + F(e['dur']))
    for e in evs:
        if e.get('rest'):
            out.append(f'rest {dur_name(e["dur"])}')
        else:
            ps = '+'.join(f'{s}{ACC.get(a, "")}{o}' + ('~' if t else '') for (s, a, o), t in zip(e['pitches'], e.get('ties') or [False] * len(e['pitches'])))
            out.append(f'{ps} {dur_name(e["dur"])}' + (' fermata' if e.get('fermata') else ''))
        if multi:
            out[-1] = f'[beat {float(F(e["onset"])) + 1:g}] ' + out[-1]
    return '; '.join(out) if out else '(empty bar)'
