"""The tempo a piece begins at, as an answer says it:

  tempo half = 60              (二分音符 = 60): the note the score prints and how many of them there are in a minute
  tempo 72                     (速度 72): a number alone counts quarter notes

It holds from the beginning up to the next tempo number read in the score, which is played as printed (export.tempo_profile). It is kept as
quarter notes a minute in answers.json: "settings": {"tempo": "120.0"}."""
import re
from fractions import Fraction as F

NOTES = {'eighth': F(1, 2), 'dotted eighth': F(3, 4), 'quarter': F(1), 'dotted quarter': F(3, 2), 'half': F(2), 'dotted half': F(3)}
LEAST, MOST = 20, 300           # quarter notes a minute an answer can give
FORM = 'tempo quarter = N'
WHICH = 'eighth, quarter, dotted quarter, half or dotted half'

_CALLED = {'eighth': r'eighth|8th|♪|八分', 'quarter': r'quarter|crotchet|♩|四分', 'half': r'half|minim|𝅗𝅥|二分'}
_NOTE = (r'(?P<dot>dotted[\s-]+|[附付]點\s*|[附付]点\s*)?(?:' + '|'.join(f'(?P<{k}>{v})' for k, v in _CALLED.items()) + r')(?P<point>\s*\.)?')
_OF_NOTES = r'(?:[\s-]*notes?|\s*音符)'
_WORD = r'(?:the\s+)?(?:tempo|速度)(?:\s+(?:is|of|the))*\s*[:：=＝是為为]?\s*'
_NUMBER, _BEGIN, _END = r'(?P<n>\d+(?:\.\d+)?)', r'(?:(?<=^)|(?<=[\n.;,，。；、]))[ \t]*', r'[ \t]*(?=$|[\n.;,，。；、])'
_SAID = [re.compile('(?i)' + _BEGIN + x + _END) for x in (rf'(?:{_WORD})?{_NOTE}{_OF_NOTES}?\s*(?:[=＝:：是]|\bis\b)\s*{_NUMBER}', _WORD + _NUMBER)]
_NO_NOTE = re.compile(rf'(?i){_BEGIN}{_WORD}(?P<x>[^\W\d][^\n.;,，。；、=＝]*?)\s*[=＝]\s*{_NUMBER}{_END}')
_SPOKEN = re.compile(f'(?i){_NOTE}{_OF_NOTES}')


def note_of(m):
    g = m.groupdict(); return ('dotted ' if g.get('dot') or g.get('point') else '') + next(k for k in _CALLED if g.get(k))


def note_named(text):
    """'eighth notes', '八分音符' -> 'eighth'; None where it names none of NOTES"""
    m = re.fullmatch(f'(?i){_NOTE}{_OF_NOTES}?', text.strip()); return note_of(m) if m else None


def another_note(said):
    """whether words of the user's own name a note other than a plain quarter: the local model gives back a number alone"""
    return any(note_of(m) != 'quarter' for m in _SPOKEN.finditer(said))


def take(said, out):
    """-> ([understood], [what is not used and why], the answer without it)"""
    found = []

    def one(m):
        note = note_of(m) if 'dot' in m.groupdict() else 'quarter'; n = float(m.group('n')); found.append((m.group(0).strip(), note, n, float(NOTES[note]) * n)); return ' '
    bad = [f'"{m.group(0).strip()}": the note is one of {WHICH}, as in "tempo half = 60"' for m in _NO_NOTE.finditer(said) if not re.fullmatch(f'(?i){_NOTE}{_OF_NOTES}?', m.group('x'))]
    said = _NO_NOTE.sub(lambda m: m.group(0) if re.fullmatch(f'(?i){_NOTE}{_OF_NOTES}?', m.group('x')) else ' ', said)
    for p in _SAID:
        said = p.sub(one, said)
    if len({q for *_, q in found}) > 1:
        return [], bad + [f'{" and ".join(chr(34) + t + chr(34) for t, *_ in found)} do not say the same. Neither is used: please give the one that is printed at the beginning'], said
    if not found:
        return [], bad, said
    text, note, n, q = found[0]
    if not LEAST <= q <= MOST:
        return [], bad + [f'"{text}" is {q:g} quarter notes a minute; {LEAST} to {MOST} can be given'], said
    out.setdefault('settings', {})['tempo'] = str(q)
    return [f'the beginning: {n:g} {note} notes a minute' + ('' if note == 'quarter' else f', which is {q:g} quarter notes a minute') + ', up to the next tempo number read in the score'], bad, said
