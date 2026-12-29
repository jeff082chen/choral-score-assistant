"""Which entries of answers.json are in a form the program reads. One it cannot read (a key it does not know, a value that is
not what that key holds, a form of an earlier version) changes nothing, and that is told: the run stops for it once (kept.py),
also with --go, and the report lists it. The file is left as the user wrote it.

FORMS says what every key holds; the keys themselves are described in questions.py, playing_order.py and answer.py. What is
empty says nothing and is passed over, whatever its key."""
import json, re
from fractions import Fraction
import omr, places, playing_order
from said import NAME_HERE

_SYSTEM, _BAR = r'p\d+\.s\d+', r'p\d+\.s\d+\.b\d+'
_ONSET = r'(?:@\d+(?:/[1-9]\d*)?)?'
_RANGES = r'\d+(?:\s*-\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*-\s*\d+)?)*'
JOINS = r'p(\d+)\.st(\d+)-(\d+)'      # "joins": page, first and last staff (staves.json, from 0)
KINDS = ('sung', 'voice imitating an instrument', 'rhythm without pitch', 'instrument', 'as read')
OLD = ('layouts', 'staves', 'bars')     # who is on which staff, as versions before "systems" kept it


def _text(pattern=r'(?s).*\S.*'):
    return lambda v: isinstance(v, str) and bool(re.fullmatch(pattern, v))


def _whole(least=0):
    return lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= least


def _list(of):
    return lambda v: isinstance(v, list) and all(map(of, v))


def _made(need, may=None):
    """a dict with the entries of need, and maybe those of may, each as its test says"""
    every = {**need, **(may or {})}
    return lambda v: isinstance(v, dict) and set(need) <= set(v) <= set(every) and all(every[k](x) for k, x in v.items())


def _or_none(test):
    return lambda v: v is None or test(v)


_who = lambda v: _text()(v) and NAME_HERE not in re.split(r'\W+', v)       # a name, and not what stands for one where it is told how to write it
_flag, _any_text = (lambda v: isinstance(v, bool)), (lambda v: isinstance(v, str))
_place = _text(_BAR + r'(?:[<>]\d+)?')
_pitch = lambda v: isinstance(v, list) and len(v) == 3 and _text('[A-G]')(v[0]) and all(isinstance(x, int) for x in v[1:])
_change = _made({'staff': _whole(), 'from': _text(r'b\d+' + _ONSET), 'voices': _who}, {'to': _or_none(_text(r'b\d+'))})
_edit = lambda v: _edit_of(v) and (v['op'] != 'len' or 'dur' in v) and (v['op'] != 'lengths' or bool(v.get('durs')) and len(v['durs']) == len(v.get('from') or []))
_edit_of = lambda v: _made(dict(staff=_whole(), op=lambda x: x in ('add', 'set', 'drop', 'insert', 'tie', 'untie', 'len', 'lengths')), dict(durs=_list(_text(r'\d+(?:/[1-9]\d*)?')), **{'from': _list(_text(r'\d+(?:/[1-9]\d*)?'))}, pitches=_list(_pitch), voice=_who, of=_pitch, dur=_text(r'\d+(?:/[1-9]\d*)?')))(v)

_fermata = lambda v: _made(dict(has=lambda x: isinstance(x, bool)), dict(onset=_text(r'\d+(?:/[1-9]\d*)?'), staves=_list(_whole()), voices=_list(_who), note=_text(r'rest|[A-G](?:#{1,2}|b{1,2})?\d')))(v) and (not v['has'] or 'onset' in v)


def _length(v):
    """a length of a bar in quarters: 8, or "5/2" where it is no whole number"""
    return type(v) is int and 1 <= v <= 16 or isinstance(v, str) and bool(re.fullmatch(r'\d{1,3}/[248]', v)) and Fraction(1, 2) <= Fraction(v) <= 16


def _setting(name, v):
    import questions
    d = questions.SETTINGS.get(name)
    if name == 'tempo':
        return not isinstance(v, bool) and bool(re.fullmatch(r'\d+(?:\.\d+)?', str(v).strip())) and float(v) > 0
    return d is not None and isinstance(v, str) and (not d['values'] or v in d['values'])


# key -> (how it is held, the test of one entry: of its value, or of its name and its value; what it should look like).
# dict: an entry for every name; list: an entry for every item; None: one value
FORMS = {
    'systems': (dict, lambda k, v: _text(_SYSTEM)(k) and _made({}, dict(staves=_list(_or_none(_who)), blank=_list(_whole()), every=_who, changes=_list(_change)))(v),
                '"p3.s1": {"staves": ["S", "A", null]}, places counted from 0'),
    'swaps': (dict, lambda k, v: _text(_BAR + _ONSET)(k) and _list(_text(r'(?:staff|voice):.+'))(v), '"p3.s1.b2@1": ["voice:S"]'),
    'notes': (dict, lambda k, v: _text(_BAR + _ONSET)(k) and _list(_edit)(v), '"p3.s1.b2@1": [{"staff": 0, "op": "add", "pitches": [["C", 0, 4]]}]'),
    'rests': (dict, lambda k, v: _text(_BAR)(k) and _made({}, {x: _whole() for x in ('before', 'after', 'is')})(v), '"p3.s1.b2": {"before": 16}'),
    'octaves': (dict, lambda k, v: _text(_SYSTEM)(k) and isinstance(v, dict) and all(_text(r'\d+')(n) and d in (-1, 0) and not isinstance(d, bool) for n, d in v.items()),
                '"p3.s1": {"0": -1}, the staves of a system counted from 0: -1 an octave lower, 0 as written'),
    'lengths': (dict, lambda k, v: _text(_BAR)(k) and _length(v), '"p3.s1.b2": 8 or "5/2", quarter notes, from 1/2 to 16'),
    'fermatas': (dict, lambda k, v: _text(_BAR)(k) and _list(_fermata)(v), '"p3.s1.b2": [{"has": false}, {"has": true, "onset": "2", "staves": [0], "voices": ["S"]}], the moment in quarter notes from the start of the bar; "note": "C4" or "rest", one of what begins there'),
    'counts': (dict, lambda k, v: _text(_SYSTEM)(k) and _whole(1)(v) and v <= 40, '"p3.s1": 5, the bars of a system'),
    'voices': (dict, lambda k, v: _made(dict(kind=lambda x: x in KINDS), dict(group=_any_text, bars=_text(f'(?:{_RANGES})?'), timbre=_any_text))(v),
               f'"S": {{"kind": one of {", ".join(KINDS)}, "group": "", "bars": "", "timbre": ""}}'),
    'groups': (dict, lambda k, v: _list(_text())(v), '"choir 1": ["S1", "A1"]'),
    'timbres': (dict, lambda k, v: _text()(v), '"T2": "cello"'),
    'settings': (dict, _setting, 'the names and values questions.md lists'),
    'joins': (list, _text(JOINS), '"p5.st0-5", a page and its first and last staff counted from 0'),
    'cuts': (list, _text(r'p\d+\.st[1-9]\d*'), '"p7.st4", a page and the staff the lower system begins with, counted from 0'),
    'reading_options': (list, lambda v: v in list(omr.SWITCHES), 'one of ' + ', '.join(omr.SWITCHES)),
    'said': (list, _any_text, 'text'), 'unclear': (list, _any_text, 'text'),
    'unpitched': (None, _text(rf'\s*[^\s:,][^:,]*(?::[\d\s-]+)?(?:,\s*[^\s:,][^:,]*(?::[\d\s-]+)?)*'), '"T2:9-40,B2:1-8"'),
    'confirmed': (None, _flag, 'true or false')}
ORDER = {
    'times': (_made({'from': _place, 'to': _place, 'times': _whole(1)}), '{"from": "p3.s0.b1", "to": "p3.s1.b2", "times": 3}'),
    'jumps': (_made(dict(after=_place, to=_place), {**{k: _or_none(_place) for k in ('stop', 'coda_from', 'coda_to')}, 'repeats': _flag}), '{"after": "p5.s0.b2", "to": "p3.s0.b0"}'),
    'endings': (_made({'from': _or_none(_place), 'to': _place}), '{"from": "p5.s0.b3", "to": "p6.s1.b1"}'),
    'only': (_made({'from': _place, 'to': _place, 'voices': _list(_text()), 'times': lambda v: v == 'last' or _list(_whole(1))(v)}),
             '{"from": "p2.s0.b0", "to": "p2.s1.b0", "voices": ["S"], "times": [2]}, or "times": "last"'),
    'left_out': (_made({'from': _place, 'to': _place}), '{"from": "p1.s1.b2", "to": "p1.s1.b3"}')}


def empty(v):
    return v is None or isinstance(v, (str, list, dict)) and not v


def split(raw):
    """-> (the answers that can be read, [(where it stands: (key, name ...), or (key, number) in a list, its value, why it is not used)] of the others)"""
    if not isinstance(raw, dict):
        return {}, [] if empty(raw) else [((), raw, 'answers.json holds no answers by their names ({...})')]
    good, bad = {}, []

    def part(at, held, how, test, like):
        """the entries of one key that are in its form"""
        why = f'not in the form read here: {like}'
        if not isinstance(held, how):
            bad.extend([] if empty(held) else [(at, held, why)])
            return how()
        if how is list:
            bad.extend(((*at, i), v, why) for i, v in enumerate(held) if not test(v) and not empty(v))
            return [v for v in held if test(v)]
        fits = {k: test(k, v) for k, v in held.items()}
        bad.extend(((*at, k), v, why) for k, v in held.items() if not fits[k] and not empty(v))
        return {k: v for k, v in held.items() if fits[k]}

    for key, v in raw.items():
        if key == 'order':
            if not isinstance(v, dict):
                bad += [] if empty(v) else [((key,), v, 'not in the form read here: ' + ', '.join(f'"{k}": [...]' for k in ORDER))]
                continue
            good[key] = {k: part((key, k), x, list, *ORDER[k]) for k, x in v.items() if k in ORDER}
            bad += [((key, k), x, f'"order" holds {", ".join(ORDER)}') for k, x in v.items() if k not in ORDER and not empty(x)]
        elif key in FORMS:
            how, test, like = FORMS[key]
            if how:
                good[key] = part((key,), v, how, test, like)
            elif empty(v) or test(v):
                good[key] = v
            else:
                bad.append(((key,), v, f'not in the form read here: {like}'))
        elif key in OLD and isinstance(v, dict):
            bad += [((key, k), x, 'a form of an earlier version, which is not read any more') for k, x in v.items() if not empty(x)]
        elif not empty(v):
            bad.append(((key,), v, 'the program knows no such key'))
    return good, bad


def put_back(answers, bad):
    """answers with the entries that could not be read as they stood, for the file: it stays the user's. Where answers has one
    of its own in that place, that one holds"""
    for at, v, _ in bad:
        here = answers
        for k in at[:-1]:
            here = here.setdefault(k, [] if isinstance(at[-1], int) and k == at[-2] else {})
        if isinstance(here, list):
            here += [v] if v not in here else []
        elif at and empty(here.get(at[-1])):
            here[at[-1]] = v
    return answers


def names_of(v):
    """the names an old answer gave the staves of a system: a list, or one text with spaces between"""
    return v.split() if isinstance(v, str) else [str(x) for x in v] if isinstance(v, list) else []


def again(at, v, voices, shapes, slots):
    """an answer of an earlier version in words that are read now, for the user to copy; None where nothing there is like it"""
    import questions
    names, how = names_of(v), ', '.join(names_of(v))
    if at[0] == 'layouts':
        i = questions.layout_ids(voices)[0].get(at[1])
        return f'{i}: {how}' if i and len(names) == len(at[1].split()) else None
    m = re.fullmatch(rf'({_SYSTEM})\.(st|b)(\d+)', at[1]) if at[0] in ('staves', 'bars') else None
    s = shapes.get(m.group(1)) if m else None
    if not s or not s['number']:
        return None
    n = int(m.group(3))
    if at[0] == 'staves':
        return f'{places.said(m.group(1), shapes)} staff {n + 1} is {v}' if m.group(2) == 'st' and isinstance(v, str) and n < len(s['staves']) else None
    return f'bar {slots.index(at[1]) + 1}: {how}' if m.group(2) == 'b' and at[1] in slots and len(names) == len(s['staves']) else None


def told(bad, voices, shapes, slots):
    """-> {name: what the user is told} of the entries that are not used. The name holds the value: another one is another answer"""
    out = {}
    for at, v, why in bad:
        at = tuple(k for k in at if isinstance(k, str))         # not by its number in a list: that changes where another is taken out
        key = ' '.join(f'"{k}"' for k in at) or 'answers.json'
        m = re.match(rf'({_SYSTEM}(?:\.b\d+)?)(?:\.st(\d+))?', at[-1]) if at else None
        where = f' ({places.said(m.group(1), shapes)}{f" staff {int(m.group(2)) + 1}" if m.group(2) else ""})' if m else ''
        text = json.dumps(v, ensure_ascii=False); copy = again(at, v, voices, shapes, slots) if at else None
        out[f'not read {json.dumps(at)} {text}'] = f'{key}{where}: {text} - {why}' + (f'. If it still holds, answer: {copy}' if copy else '')
    return out
