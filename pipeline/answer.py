#!/usr/bin/env python3
"""The user's answer in their own words -> answers.json, by the local model; what it understood is printed back.

usage: answer.py JOB.json "上面一組有歌詞是人聲，下面一組是人聲模仿樂器要分開，最下面是純節奏用鼓" [--model M] [--host H]
needs: work/fused.json, work/voices.json (and work/questions.json when questions.py has run)
writes: answers.json next to JOB.json (merged into what is there; the user's words are kept under "said")

The model is given the reading of the score (voices top to bottom in every layout, pages, the open questions) and
the user's words, and returns for each voice what it is (sung, a voice imitating an instrument, rhythm without pitch,
an instrument), kinds of notation the pages are to be read for besides the usual ("reading_options": omr.py SWITCHES; run.py
reads the pages again when they change), the settings of questions.py SETTINGS (language of the lyrics, Hakka accent,
romanisation, note names, tempo), the group it belongs to if the user named groups, the timbre of its audio if the user named one, corrections of names, and anything it could not
place ("unclear"). Only what the schema can express is taken over; the rest is listed back to the user, as is the
whole interpretation, so that a wrong reading of the answer is seen before the run goes on.
"""
import argparse, collections, copy, json, os, re, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import answer_form, gm, guide, names_over, omr, places, playing_order, questions, was_is
from jsonio import dump_atomic  # noqa: E402
from said import as_said, elsewhere, every_staff, number_words, one_row, other_than_said, settings_said, speaks_of  # noqa: E402
from said import places as said_places  # noqa: E402
import bars as BAR  # noqa: E402

SCHEMA = dict(type='object', required=['voices', 'renames', 'reading_options', 'settings', 'confirmed', 'unclear'], properties=dict(
    settings=dict(type='object', required=list(questions.SETTINGS), properties={
        k: dict(type='string', **(dict(enum=[''] + d['values']) if d['values'] else {})) for k, d in questions.SETTINGS.items()}),
    voices=dict(type='array', items=dict(type='object', required=['voice', 'kind', 'group'], properties=dict(
        voice=dict(type='string'), kind=dict(type='string', enum=['sung', 'voice imitating an instrument', 'rhythm without pitch', 'instrument', 'not mentioned']),
        bars=dict(type='string'), group=dict(type='string'), timbre=dict(type='string', enum=[''] + gm.NAMES)))),
    renames=dict(type='array', items=dict(type='object', required=['layout', 'staves_now', 'names', 'pages', 'systems'], properties=dict(
        layout=dict(type='string'), staves_now=dict(type='string'), names=dict(type='array', items=dict(type='string')),
        pages=dict(type='string'), systems=dict(type='string')))),
    percussion=dict(type='array', items=dict(type='object', required=['staff', 'sound'], properties=dict(
        staff=dict(type='string'), sound=dict(type='string', enum=[''] + sorted(set(gm.DRUMS.values())))))),
    reading_options=dict(type='array', items=dict(type='string', enum=list(omr.SWITCHES))),
    confirmed=dict(type='boolean'), unclear=dict(type='array', items=dict(type='string'))))
PROMPT = '''A program has read a choral score and shows its reading to the user, who answers in their own words.
Turn the answer into settings. Reading of the score:
{reading}

Settings so far (from earlier answers of the user; empty if none):
{state}

The user's new answer:
"{said}"

Return JSON:
- "voices": one entry for EVERY voice listed above, in that order. The new answer may speak about a voice by its
  name, by "all", by its place ("the upper group", "the lowest") or by a group named in the settings so far (then
  it speaks about every voice of that group). For a voice the new answer does not speak about: kind "not mentioned"
  and the rest "": its settings stay as they are. For the others, give only what the new answer says about that voice:
  "kind": how it is performed: "sung" (ordinary singing), "voice imitating an instrument" (sung on pitch, no
  words), "rhythm without pitch" (spoken, clapped, drum-like: no pitch), "instrument"; or "not mentioned" when the
  new answer does not say how this voice is performed (for example it only names the sound of its audio).
  "Some notes are ..." without a voice changes no voice and goes to "unclear" (which voice?).
  "bars": "9-40" only if the user limits the kind to certain bars, else "".
  "timbre": the General MIDI instrument its practice audio is to sound as, only if the new answer names one for this
  voice or for all ("piano" is "acoustic grand piano"), else "".
  "group": only if the new answer speaks of groups of voices by a name ("the upper group", "choir 2") or asks for a
  separate mix of several voices together: that name, in the user's own words; else "". Voices merely listed
  together ("S2, A2 and B2 are ...") are not a group. A wish for separate audio files of the groups is expressed
  by "group" and needs nothing more.
  "Upper", "lower", "top", "bottom" refer to the order of the staves in the layouts above.
- "renames": the user's corrections of what the staves are (a wrong name, a staff that is an instrument or the
  piano, two voices on one staff, a solo line, something that is no music). One entry for each layout the new
  answer corrects, and none for a layout it does not speak about (a correction of the layout with five staves says
  nothing about the layout with four). The user may speak of a layout by its short name, by quoting it, by its
  number of staves, or by the wrong names in it. In each entry:
  "layout": its short name above (L1, L2, ...).
  "staves_now": the layout as it reads now, copied from above.
  "names": what the user says each staff IS, top to bottom: the corrected names, not the names it has now. Exactly
  as many as the layout has staves, one name for each staff. Write a voice by its usual short name with its number
  (Soprano -> S, Soprano 1 -> S1, Alto 2 -> A2, Tenor -> T, Baritone I -> Bar1, Bass 2 -> B2), or as the user
  calls it when it is none of these (Solo, Tenor Solo, Lead, EnsembleMen). A soloist keeps the word Solo
  (女高音獨唱, a solo soprano: S Solo; 男低音獨唱: B Solo). The men or the women together (男聲,
  Women) are Men, Women: not one of their voices. Two voices sharing one staff are ONE
  name joined by + (S+A, T+B, Bar2+B). Each staff of the piano is "piano". Another instrument is its name
  ("double bass", "cello", "drum"). A staff that is not music to be played (an ossia, a table of ranges, an
  example) is "skip". Only a staff the user's correction does not touch keeps the name it has now.
  "pages": the pages the correction is limited to ("8", "5-6", "3,7"), or "" when it holds for every system of the
  layout. A part that says who sings a staff only in certain bars, or which of the times a bar is played a voice
  sings, or who is on ONE staff of one system (its page, system and staff given, nothing said of the other staves),
  gives no entry: a whole system is not meant. It goes to "unclear", quoted whole, with its page, system and bars.
  "systems": the systems on those pages it is limited to, counted from the top of the page ("2", "2-3"),
  or "" for all of them. The list of systems page by page above tells which layout a system has. One entry holds
  for the named systems on EACH of its pages, so "the third system of page 5 and all systems of page 6" are two
  entries (pages "5" systems "3"; pages "6" systems ""). When the user says the same layout is one thing on some
  pages and another thing on others, give one entry for each.
- "percussion": only if the new answer says what a one-line percussion staff listed above is to sound as: the
  staff's name and the sound. Else [].
- "reading_options": kinds of notation the program does not look for unless told to. List the ones on so far and
  add one only if the new answer says the score has that notation (or that it was missed); leave one out if the
  user says to turn it off. On so far: {options}. Known:
{known}
- "settings": for each setting below, the value the new answer asks for, or "" when the new answer does not speak
  about it (it then stays as it is). Now:
{settings}
- "confirmed": true if the user says the reading is right or tells you to go on.
- "unclear": every part of the answer you could not turn into one of the settings above, quoted. What a reading
  option fully expresses is not unclear.'''


FORMS_SCHEMA = dict(type='object', required=['forms'], properties=dict(forms=dict(type='array', items=dict(
    type='object', required=['part', 'form'], properties=dict(part=dict(type='integer'), form=dict(type='string'))))))
FORMS = '''A user answers questions about a score in their own words. Some parts of the answer may say in which order the bars
are played, that bars of rest are missing, or who is on one staff of one system. Write each such part in one of these forms, with bar numbers for the capitals:
  repeat A-B xN                              bars A to B are played N times in all ("twice" is x2, "once more" is x2)
  after bar A go back to bar B               and then on to the end
  after bar A go back to bar B, stop at bar C                       (D.S. or D.C. al Fine: C is the bar of the Fine)
  after bar A go back to bar B, after bar C go to bar D             (al Coda: C is the last bar before the coda, D its first bar)
  after bar A no jump
  bars A-B are the first ending             the bars under the bracket 1., left out the last time
  bars A-B are no first ending
  before bar A rest N bars                   N bars of rest stand before bar A
  after bar A rest N bars
  bar A is N bars of rest                    the bar read as bar A is the sign for N bars of rest itself
  V sings bars A-B only the Nth time         voice V sings those bars only one of the times they are played ("the last time"; "the
                                             1st and 3rd time"); V by its short name, as below; several: S, A
                                             "not the first time, only from the second" is "only the 2nd time" where they are played
                                             twice, and "not the second time" is "only the 1st time" there.
                                             One bar is "bar 13", not "bars 1-13"
  V sings bars A-B every time                only if the user takes such a limit back
  page P system S staff K is NAME            who is on one staff of one system, all counted from the top; for the bottom staff K is
                                             the word last, for any other its number. NAME: a voice by its
                                             short name (女高音 S, 次女高音 Mz, 女低音 A, 男高音 T, 男中音 Bar, 男低音 B;
                                             soprano S, mezzo Mz, alto A, tenor T, baritone Bar, bass B; S Solo; T+B for two on one staff; T2 only if the user says second tenor), piano, an instrument, or skip
                                             Two staves: "page 5 system 3 staff 2 is T, page 5 system 3 staff 3 is A"
  page P system S staff K bars A-B are NAME  who sings a part of that staff (only bar A: "bar A is NAME")
Add ", with repeats" behind a jump only if the user says the repeats are taken again after it. A bar may also be named as
"page 2 system 3 bar 1" if the user does so. Bar numbers come from the user's words, or from the questions below where the
user plainly answers one of them. Never work out or guess a number: if one is missing, or the part speaks of something else
(who sings without saying which page, system and staff, single notes, tempo, words), its form is "".

The questions the user was asked:
{questions}

The whole answer: "{said}"

Its parts:
{parts}

Return JSON "forms": for every part its number and its form.'''


def in_forms(parts, said, qs, systems, voices, out, ask):
    """the parts of an answer the settings have no place for, read once more as sentences about the playing order and bars of
    rest and who is on a staff: the model writes them in the forms the user could have written, and those are read as if the user had. A form that is
    not one, or that names a bar or a voice neither the user nor a question named, is not used.
    -> ([what was understood], [the parts still not understood, with the reason where one was understood and cannot be done])"""
    notes = [q['note'].replace(playing_order.COUNTED, '').strip() for q in qs if q['kind'] in ('playing order', 'bars of rest', 'who sings')]
    known = number_words(said) | said_places(said)['time'] | {int(x) for n in notes for ab in re.findall(r'\bbars? (\d+)(?:-(\d+))?|repeat (\d+)-(\d+)|only the (\d+)(?:st|nd|rd|th) time|page (\d+) system (\d+) staff (\d+)', n) for x in ab if x}
    got = ask(FORMS.replace('{questions}', '\n'.join('- ' + n for n in notes) or '(none)').replace('{said}', said)
              .replace('{parts}', '\n'.join(f'{i}. {p}' for i, p in enumerate(parts, 1))), FORMS_SCHEMA)
    commas = lambda form: re.sub(r'^(?:(?:S|A|T|B|Bar|Mz)\d?[ +,]+)+(?=\S+ sings\b)', lambda m: re.sub(r'[ +,]+', ', ', m.group(0)), form.strip())
    forms = {f['part']: commas(f['form']) for f in got['forms']}; told, left = [], []; whole = every_staff(forms.values(), said)
    for i, p in enumerate(parts, 1):
        form = forms.get(i, ''); trial = copy.deepcopy(out); last = None
        def lowest(m):          # the bottom staff: its number is the page's, not the user's
            nonlocal last
            there = [s for s in systems if s['page'] == int(m.group(2))][int(m.group(3)) - 1:int(m.group(3))]
            if not there:
                return m.group(0)
            last = len(there[0]['staves']); return m.group(1) + (str(last) if m.group(4).lower() == 'last' else m.group(4))
        if re.search(r'(?i)最[下底]|\b(?:bottom|lowest|last)\b', said):
            form = re.sub(r'(?i)(page (\d+) system (\d+) staff )(last|\d+)\b', lowest, form)
        a, bad, rest = playing_order.take_rests(form, systems, trial)
        b, bad2, rest = playing_order.take(rest, systems, trial)
        d, bad4, rest = names_over.take(rest, systems, voices, trial, staff_name, NAME.match)
        c, bad3, rest = one_staff(rest, dict(systems=systems), trial); c, bad3 = d + c, bad4 + bad3
        named = {int(x) for x in re.findall(r'\d+', re.sub(r'x\s*\d+', '', form))}       # how often is shown back, the bars are checked
        sure = not re.search(r'\w', rest) and named <= known | {last} and as_said(form, said, notes) and (whole or not re.search(r'(?i)\bstaff\b', form))
        if (a or b or c) and not (bad or bad2 or bad3) and sure:
            out.clear(); out.update(trial); told += [f'"{p}" -> {t}' for t in a + b + c]
        else:
            left.append(p + (f' (read as "{form}": {"; ".join(bad + bad2 + bad3)})' if sure and (bad or bad2 or bad3) else ''))
    return told, left


def reading(fused, voices, qs, percussion=()):
    ids, where = questions.layout_ids(voices)
    count = collections.Counter(i for ss in where.values() for _, _, i in ss)
    L = [f'Voices: {", ".join(voices["voices"])}', 'Layouts (staves top to bottom; v: voice, k: keyboard, i: instrument, s: skipped):']
    L += [f'- {i}: "{k}" ({len(k.split())} staves, {count[i]} systems)' for k, i in ids.items()]
    L += ['Systems page by page, top to bottom: ' + '; '.join(f'page {p}: {" ".join(i for _, _, i in ss)}' for p, ss in where.items())]
    words = collections.Counter(); n = collections.Counter()
    for v in voices['systems']:
        for x, e in zip(v['staves'], (v.get('evidence') or {}).get('staves') or []):
            for name in x['voices']:
                n[name] += 1; words[name] += bool(e.get('lyrics'))
    L += ['Staves with words under them: ' + ', '.join(f'{v} {words[v]} of {n[v]} systems' for v in voices['voices'])]
    if percussion:
        L += ['One-line percussion staves: ' + ', '.join(percussion)]
    if qs:
        L += ['Open questions:'] + [f'- page {q["page"]}: {q["note"]}' for q in qs]
    return '\n'.join(L)


JOINS = r'\s*(?:\+|&|/|,|、|\band\b|和|與|与|及)\s*'


def staff_name(text):
    """a name the answer gives a staff, in the form questions.role_of reads: "Soprano and Alto" -> "S+A",
    "Tenor Solo" as it is, "piano", "instrument:double bass", "skip" """
    import voices as V
    t = ' '.join(str(text).split()); low = t.lower()
    if low in ('skip', 'not music', 'none', 'ossia'):
        return 'skip'
    if low in ('piano', 'keyboard', 'pf', 'pno', 'organ', 'accompaniment'):
        return 'piano'
    if low in ('instrument', '-'):
        return 'instrument'
    t = re.sub(r'(?<=[A-Za-z.]) ?\b(II|I)\b', lambda m: ' 2' if m.group(1) == 'II' else ' 1', t)     # Bass II
    parts = [x for x in re.split(JOINS, t) if x]
    for i, x in enumerate(parts):                   # "Tenor 1 and 2": the number alone goes with the name before it
        if i and re.fullmatch(r'[12]', x) and re.search(r'\D[12]$', parts[i - 1]):
            parts[i] = parts[i - 1][:-1] + x
    known = [V.label_voices(x) for x in parts]
    if all(known):                                  # every part is a voice name as scores print them
        return '+'.join(v for k in known for v in k)
    if len(parts) == 1 and known[0] is None:        # a name of an instrument
        return 'instrument:' + t
    if len(parts) > 1 and all(k is not None for k in known):
        return '+'.join('+'.join(k) if k else x for k, x in zip(known, parts))
    return t


def numbers(text):
    """'8', '5-6', '3,7' -> the set of numbers; None when nothing is said"""
    out = set()
    for a, b in re.findall(r'(\d+)(?:\s*[-–]\s*(\d+))?', str(text or '')):
        out.update(range(int(a), int(b or a) + 1))
    return out or None


def one_name(text, own=()):
    """is this the name of what is on one staff, as a whole: a voice ("Tenor", "Bass II"), a soloist ("Tenor Solo"), the men or the women,
    the piano, an instrument, "skip", or a name the piece has (own)? Two voices behind one another ("S A") are none"""
    import voices as V
    t = re.sub(r'(?<=[A-Za-z.]) ?\b(II|I)\b', lambda m: f' {len(m.group(1))}', ' '.join(text.split())); low = t.lower(); alone = re.sub(r'(?i)\b(?:solo(?:ist)?|lead)\b\.?', ' ', t); found = V.label_voices(t)
    parts = re.split(r'\s*[+&/]\s*', t)
    if not t or len(parts) > 1:                 # two voices on one staff
        return t in own or len(parts) > 1 and all(one_name(x, own) for x in parts)
    if t in own or low in (*gm.NAMES, *gm.DRUMS.values(), 'double bass') or re.fullmatch(r'(?:ensemble ?)?(?:men|women)', low):
        return True
    if alone != t:                      # a soloist: of one voice, or of none that is named; maybe with a number
        return bool(re.fullmatch(r'[\s\d]*', alone)) or len(V.label_voices(re.sub(r'\s\d+\s*$', '', alone)) or ()) == 1
    return staff_name(t) in ('piano', 'skip', 'instrument') or found is None and ' ' not in t or len(found or ()) == 1


def rows_named(body, n, own=()):
    """the names of the n staves of a layout as the user wrote them -> (the names, None for a staff left open; None where they are not made
    out), or, where the words can be one name or n of them, (None, [the n names]). A comma stands between two staves ("1=" too); without one
    the words are one name if that is what they are, else one name each, if there is one for every staff and each is a name"""
    left_open = lambda x: None if re.fullmatch(r'[?？_\s]*', x) else x
    if re.search(r'\d\s*[=＝]', body):
        parts = [x.strip(' ,，、|') for x in re.split(r'(?:^|(?<=[\s,，、|]))(?=\d+\s*[=＝])', body) if x.strip(' ,，、|')]
        by_number = [re.fullmatch(r'(\d+)\s*[=＝]\s*([^,，、|]*)', x) for x in parts]; at = {int(x.group(1)): x.group(2) for x in by_number if x}
        return ([left_open(at.get(k, '')) for k in range(1, n + 1)] if all(by_number) and len(at) == len(parts) and set(at) <= set(range(1, n + 1)) else None), None
    if re.search(r'[,，、|]', body):
        names = [x.strip() for x in re.split(r'[,，、|]', body)]
        names = names if len(names) == n else [x for x in names if x]
        return ([left_open(x) for x in names] if len(names) == n else None), None
    words = body.split(); each = len(words) == n and all(left_open(x) is None or one_name(x, own) for x in words)
    if n > 1 and each and one_name(body, own):
        return None, words
    return ([left_open(body)] if n == 1 and (each or one_name(body, own)) else [left_open(x) for x in words] if each else None), None


def on_one_line(said, sizes, own=()):
    """names written one under another, behind the short name of their layout, on one line with commas: as many as the layout has staves
    (sizes: {'L1': 4}). A line that names no staff ends them"""
    out = []; room = 0
    for line in said.split('\n'):
        head = re.match(r'\s*(L\d+)\b[^:：=]*[:：=]\s*(.*)$', line); t = line.strip(' \t,，、')
        if head and head.group(1) in sizes:
            rest = head.group(2).strip(' ,，、'); room = sizes[head.group(1)] - len([x for x in re.split(r'[,，、|]', rest) if x.strip()]); fresh = not rest
            out.append(line.rstrip(' ,，、') if room > 0 else line)
        elif room > 0 and t and (re.fullmatch(r'\d+\s*[=＝][^,，、|]*|[?？_]+', t) or one_name(t, own)):
            out[-1] += (' ' if fresh else ', ') + t; room -= 1; fresh = False
        else:
            room = 0; out.append(line)
    return '\n'.join(out)


def written_out(said, voices):
    """Corrections the user wrote out in the sure form, which needs no model to be understood:
        L3: Solo, S, A, T, B, piano, piano          every system of layout L3 (rows_named: names by commas, by new lines, or by spaces)
        L2 p8 s3: T, B, piano, piano                layout L2 on page 8, third system from the top (p5-6, s2-3)
        'v:S v:A k: k:' is T B piano piano          the layout quoted as it is shown
        L3: 1=S, 2=?, 3=T                           staff by staff, as questions.md writes it out; one left out, empty or "?" is not named
    -> ([rename entries as the model gives them], the answer without them)"""
    ids, _ = questions.layout_ids(voices); own = {questions.now_named(x) for v in voices['systems'] for x in v['staves']} | set(voices['voices'])
    said = on_one_line(said, {i: len(k.split()) for k, i in ids.items()}, own); found = []

    def take(m):
        lay = m.group('id') or next((i for k, i in ids.items() if k == ' '.join(m.group('key').split())), None)
        if lay is None or lay not in ids.values():
            return m.group(0)
        n = len(next(k for k, i in ids.items() if i == lay).split())
        body = m.group('names').strip()
        names, either = rows_named(body, n, own)
        if names is None and not either:
            return m.group(0)               # not in the form: left to the model, which tells what it cannot place
        found.append(dict(layout=lay, names=names or [], pages=m.group('pages') or '', systems=m.group('systems') or '', **(dict(either=either) if either else {})))
        return ' '
    scope = r'(?:\s+p(?:ages?)?\.?\s*(?P<pages>\d+(?:\s*[-,]\s*\d+)*))?(?:\s+s(?:ystems?)?\.?\s*(?P<systems>\d+(?:\s*[-,]\s*\d+)*))?'
    names = r'(?P<names>[^\n;；。]+?)(?=\.(?:\s|$)|[\n;；。]|$)'
    q0, q1 = '[\'"‘“「]', '[\'"’”」]'
    rest = re.sub(r'(?<![A-Za-z0-9])(?P<id>L\d+)' + scope + r'\s*(?:[:：=]|->|→)\s*(?P<key>)' + names, take, said)
    rest = re.sub(q0 + r'(?P<key>[vkis]:[^\'"’”」]*)' + q1 + '(?P<id>)' + scope + r'\s*(?:is|are|[:：=]|->|→|是|改成)\s*' + names, take, rest)
    return sorted(found, key=lambda r: bool(r['pages'] or r['systems'])), rest       # what is said of one system holds over what is said of all, in any order


def set_aside(said, fused, out):
    """what the user wrote about a system left out of the piece (questions.py, 'set aside'), in the form the question
    gives: 'p4.s1: S' -> (what was done, what could not be, the answer without it). The names go to answers.json
    "systems"; fuse.py then takes the system in, or leaves it out without asking again."""
    told, bad = [], []; there = {questions.slot_of(x): x for x in fused.get('set_aside') or []}

    def take(m):
        slot = m.group(1).lower(); names = [staff_name(t) for t in re.split(r'[,，、]', m.group(2)) if t.strip()]
        if slot not in there:
            bad.append(f'{slot}: no system with that name is left out of the piece'); return ' '
        if len(names) != len(there[slot]['staves']):
            bad.append(f'{slot} has {len(there[slot]["staves"])} staves, {len(names)} names were given'); return ' '
        out.setdefault('systems', {})[slot] = dict(staves=names)
        told.append(f'{slot}: ' + (f'part of the piece, as {", ".join(names)}' if set(names) != {'skip'} else 'stays out of the piece')); return ' '
    rest = re.sub(r'(?i)(?<![A-Za-z0-9])(p\d+\.s\d+)\s*[:：=]\s*([^\n;；。]+?)(?=\.(?:\s|$)|[\n;；。]|$)', take, said)
    return told, bad, rest


def still_open(fused, out):
    """the systems left out of the piece that no answer has settled yet, each with the form that settles it: an answer in
    other words is not read as one about them, and must not look as if it had been"""
    done = out.get('systems') or {}
    return [f'page {x["page"]} system {x["system"] + 1} is still left out of the piece, and this answer does not settle it. '
            f'If it is music of the piece, answer "{s}: " and what each staff is (as "{s}: S"); if not, "{s}: skip"'
            for x in fused.get('set_aside') or [] for s in [questions.slot_of(x)] if s not in done]


def joined_systems(said, fused, out, tops):
    """Two systems of a page that are one system (the line that joins their staves was not seen), written out:
        page 5 systems 1+2 are one system       (also p5 s1+2: one system; 第 5 頁第 1、2 系統是同一個系統)
    systems are counted from 1 down the page as the reading shows them now. Kept in answers.json "joins" by the
    staves they hold, as the image detector found them (tops: questions.image_tops; "p5.st0-5": the staves of page 5
    from the first to the sixth are one system), which stay the same when the systems are found otherwise.
    -> ([understood], [not placed], the answer without them)"""
    told, bad = [], []

    def take(m):
        page, a, b = int(m.group('page')), int(m.group('a')), int(m.group('b'))
        here = [s for s in fused['systems'] if s['page'] == page]
        if b != a + 1 or not 1 <= a < len(here):
            bad.append(f'page {page} systems {a}+{b}: ' + (f'page {page} has {len(here)} systems as read here' if b == a + 1
                                                         else 'only a system and the one right under it can be put together'))
            return ' '
        joins = questions.staves_joined(here[a - 1], here[b - 1], tops)
        if joins is None:
            bad.append(f'page {page} systems {a}+{b}: no staff of them is one the page image shows')
            return ' '
        out['joins'] = sorted(set(out.get('joins') or []) | {joins})
        # what was said before about a place on this page counted its systems as they were: it is taken back
        gone = [(kind, k) for kind in ('systems', 'swaps', 'notes', 'rests') for k in (out.get(kind) or {}) if k.startswith(f'p{page}.s')]
        for kind, k in gone:
            del out[kind][k]
        for kind, given in (out.get('order') or {}).items():       # the playing order: an entry that names a bar of this page
            left = [x for x in given if not any(str(v).startswith(f'p{page}.s') for v in x.values())]
            gone += [(kind, x) for x in given if x not in left]
            out['order'][kind] = left
        told.append(f'page {page}: systems {a} and {b} are one system (joined by your answer)'
                    + (f'; {len(gone)} earlier answers about places on this page are taken back, say them again if they still hold' if gone else ''))
        return ' '
    num = r'(?:s(?:ystems?)?\.?\s*)?'
    rest = re.sub(r'(?i)p(?:ages?)?\.?\s*(?P<page>\d+)\s*[,:]?\s*s(?:ystems?)?\.?\s*(?P<a>\d+)\s*(?:\+|&|and)\s*' + num
                  + r'(?P<b>\d+)\s*[:=]?\s*(?:are|is)?\s*(?:one|the same|a single)\s+system', take, said)
    rest = re.sub(r'第\s*(?P<page>\d+)\s*頁\s*[,，的]?\s*第?\s*(?P<a>\d+)\s*(?:[、,，+和與跟]|以及)\s*第?\s*(?P<b>\d+)\s*(?:個)?系統\s*(?:是|為|應該是|合併成|合併為|併成)?\s*(?:同一個|同一|一個)\s*系統', take, rest)
    return told, bad, rest


def bar_changes(said, fused, voices, out):
    """Corrections written out for a place inside a system, where voices change staff:
        bar 29: T, B, piano, piano        (also b29, m. 29, 第 29 小節)
    what the staves of the system that holds bar 29 are from that bar to its end; bars are counted from 1 at the
    first bar of the piece, as the questions list them. -> ([what was understood], [what could not be placed],
    the answer without them)"""
    fb = questions.first_bars(fused); told, bad = [], []
    no = playing_order.numbers(fused['systems']); every = playing_order.slots(fused['systems'])

    def system_of(n):
        si = next((i for i in range(len(fb) - 1, -1, -1) if fb[i] <= n), None)
        if si is None or n > len(every):
            bad.append(f'no bar {n} in this piece (it has {len(every)} bars as counted here)'); return None, None
        if n not in no[si]:
            bad.append(f'bar {n} is a bar of rest an answer put in: nothing can be changed there'); return None, None
        return si, fused['systems'][si]

    def standing(si, col):
        """the voices of every staff of a system in bar col, with what this answer and the ones before it changed"""
        s = fused['systems'][si]; row = [dict(role=r['role'], voices=r['voices']) for r in voices['systems'][si]['staves']]
        questions.apply_answers([row], [s], out)
        return [questions.role_at(x, col, s['lengths'][col])['voices'] for x in row]

    def moment(s, k, col, nth, n):
        """when the nth note of staff k begins in bar col (rests are not counted) -> the onset, or None"""
        ons = sorted({F(e['onset']) for e in BAR.adopted(s['staves'][k]['bars'][col]) if not e['rest'] and e['pitches']})
        if nth > len(ons):
            bad.append(f'bar {n}: staff {k + 1} has {len(ons)} notes there, not {nth}'); return None
        return ons[nth - 1]

    def swap(m):
        n = int(m.group('n') or m.group('n2')); si, s = system_of(n)
        if s is None:
            return ' '
        v = staff_name(m.group('voice')); col = no[si].index(n)
        now = standing(si, col)
        k = next((k for k, vs in enumerate(now) if v in vs), None)
        k = next((k for k, vs in enumerate(now) if any(v.startswith(x) or x.startswith(v) for x in vs)), None) if k is None else k
        if k is None:
            bad.append(f'bar {n}: no staff holds {v} there'); return ' '
        nth = int(m.group('nth') or m.group('nth2') or 1); on = moment(s, k, col, nth, n)
        if on is None:
            return ' '
        on_staff = standing(si, col)[k]
        if len(on_staff) > 1:           # which lines cross: the voices that share the staff,
            what, text = f'staff:{k}', f'{" and ".join(on_staff)}, which share staff {k + 1}, cross'
        else:                           # or the parts or lines of the one voice written on it
            what, text = f'voice:{on_staff[0]}', f'the lines of {on_staff[0]} (its numbered parts, or the halves it divides in) cross'
        slot = out.setdefault('swaps', {}).setdefault(f'p{s["page"]}.s{s["system"]}.b{col}@{on}', [])
        if what not in slot:
            slot.append(what)
        told.append(f'bar {n} from note {nth} of staff {k + 1} (beat {on + 1}) to the end of the bar: {text} (the notes go to them the other way round)')
        return ' '
    nth_ = r'(?:\s*(?:,?\s*notes?\s*(?P<nth>\d+)|第\s*(?P<nth2>\d+)\s*個?音符?(?:開始|起)?))?'
    bar_ = r'(?:(?<![A-Za-z0-9])(?:bars?|b|mm?\.?|measures?)\s*(?P<n>\d+)|第\s*(?P<n2>\d+)\s*小節(?:開始|起)?)'

    def take(m):
        n = int(m.group('n'))
        si, s = system_of(n)
        if s is None:
            return ' '
        body = m.group('names').strip()
        names = [x.strip() for x in re.split(r'[,，、|]', body) if x.strip()] if re.search(r'[,，、|]', body) else body.split()
        names = [staff_name(x) for x in names]
        if len(names) != len(s['staves']):
            bad.append(f'the system with bar {n} (page {s["page"]}) has {len(s["staves"])} staves, the answer names {len(names)} '
                       f'({", ".join(names)}): say what each staff is, top to bottom'); return ' '
        col = no[si].index(n); nth = m.group('nth'); on = F(0); where = ''
        if nth:
            # the note is counted on the topmost staff whose voices change
            has_notes = lambda k: any(not e['rest'] and e['pitches'] for e in BAR.adopted(s['staves'][k]['bars'][col]))
            k = next((k for k, (old, t) in enumerate(zip(standing(si, col), names))
                      if questions.role_of(t)['voices'] != old and has_notes(k)), None)
            k = next((k for k, t in enumerate(names) if questions.role_of(t)['role'] == 'voice' and has_notes(k)), 0) if k is None else k
            on = moment(s, k, col, int(nth), n)
            if on is None:
                return ' '
            where = f' note {nth} of staff {k + 1} (beat {on + 1})'
        at = f'b{col}' + (f'@{on}' if on else ''); here = out.setdefault('systems', {}).setdefault(places.slot(s), {})
        here['changes'] = [c for c in here.get('changes') or [] if c['from'] != at] + [{'staff': k, 'from': at, 'voices': t} for k, t in enumerate(names)]
        told.append(f'from bar {n}{where} to the end of its system (page {s["page"]}, bars {fb[si]}-{(fb + [len(every) + 1])[si + 1] - 1}) -> {" | ".join(names)}')
        return ' '
    def pitches(text):
        out = []
        for st, acc, o in re.findall(r'([A-Ga-g])([#b♯♭]{0,2})(\d)', text or ''):
            out.append([st.upper(), sum({'#': 1, '♯': 1, 'b': -1, '♭': -1}[x] for x in acc), int(o)])
        return out

    def edit(m):
        """a note written by hand: added to a note of the staff, put in its place, taken away, or put in at a beat"""
        n = int(m.group('n') or m.group('n2')); si, s = system_of(n)
        if s is None:
            return ' '
        v = staff_name(m.group('voice')); col = no[si].index(n)
        now = standing(si, col)
        k = next((k for k, vs in enumerate(now) if v in vs), None)
        k = next((k for k, vs in enumerate(now) if any(v.startswith(x) or x.startswith(v) for x in vs)), None) if k is None else k
        if k is None:
            bad.append(f'bar {n}: no staff holds {v} there'); return ' '
        word = m.group('op').lower()
        op = 'add' if word in ('add', '加', '加上') else 'set' if word in ('set', '改', '改成') else \
            'insert' if word in ('insert', '插入') else 'drop'
        ps = pitches(m.group('pitches'))
        if op != 'drop' and not ps:
            bad.append(f'bar {n}: {word} needs the notes, as C4 (middle C), F#4, Bb3'); return ' '
        L = F(s['lengths'][col])
        if m.group('beat'):
            on = F(m.group('beat')).limit_denominator(48) - 1
            if not 0 <= on < L:
                bad.append(f'bar {n} has {L} beats, there is no beat {m.group("beat")}'); return ' '
        else:
            on = moment(s, k, col, int(m.group('nth') or m.group('nth2') or 1), n)
            if on is None:
                return ' '
        e = dict(staff=k, op=op, pitches=ps)
        if op == 'insert':
            e['dur'] = str(min(F(m.group('len') or 1).limit_denominator(48), L - on))
        out.setdefault('notes', {}).setdefault(f'p{s["page"]}.s{s["system"]}.b{col}@{on}', []).append(e)
        names = ' '.join(f'{a}{"#" * b if b > 0 else "b" * -b}{o}' for a, b, o in ps)
        told.append(f'bar {n}, staff {k + 1} ({"+".join(now[k])}), beat {on + 1}: ' + dict(
            add=f'{names} added to the note there', set=f'the note there becomes {names}', drop='the note there is taken away',
            insert=f'{names} put in, {e.get("dur")} quarter notes long')[op])
        return ' '
    at_ = r'(?:\s*(?:,?\s*notes?\s*(?P<nth>\d+)|第\s*(?P<nth2>\d+)\s*個?音符?|,?\s*beat\s*(?P<beat>\d+(?:\.\d+)?)))?'
    said = re.sub(bar_ + at_ + r'\s*(?P<voice>[A-Za-z][\w\-]*)\s*(?P<op>add|insert|set|drop|remove|加上?|插入|改成?|刪除?)'
                  r'[\s:：]*(?P<pitches>(?:[A-Ga-g][#b♯♭]{0,2}\d[\s,+]*)+)?(?:\s*(?:len|長度)\s*(?P<len>\d+(?:[./]\d+)?))?', edit, said)
    rest = re.sub(bar_ + nth_ + r'\s*(?:[:：=]|->|→)\s*(?P<names>[^\n;；。]+?)(?=\.(?:\s|$)|[\n;；。]|$)', lambda m: take(_Both(m)), said)
    # the crossings after the changes: they speak of the staves as the changes leave them
    rest = re.sub(bar_ + nth_ + r'\s*(?:swap|cross|交叉|對調|交換)\s*(?P<voice>[A-Za-z][\w\-]*)', swap, rest)
    rest = re.sub(bar_ + nth_ + r'\s*(?P<voice>[A-Za-z][\w\-]*)\s*(?:交叉|對調|交換)', swap, rest)
    return told, bad, rest


NAME = re.compile(r'[A-Z]|piano$|instrument|skip$')         # a name of a voice begins with a capital letter: "is wrong" names none
OF_BARS = re.compile(r'(?i)小節|\b(?:bars?|measures?|mm?\.)\s*\d')
_STAFF = [re.compile(r'(?i)(?<![A-Za-z])p(?:age)?\.?\s*(?P<page>\d+)[\s,，]*s(?:ystem)?\.?\s*(?P<system>\d+)[\s,，]*staff\s*(?P<staff>\d+)\s*(?:is|[:：=]|->|→)\s*(?:an?\s+)?(?P<name>[^\n,，;；。]+?)(?=\.(?:\s|$)|[\n,，;；。]|$)'),
          re.compile(r'第?\s*(?P<page>\d+)\s*頁[\s,，的]*第?\s*(?P<system>\d+)\s*個?系統[\s,，的]*第?\s*(?P<staff>\d+)\s*行(?:譜表?)?\s*(?:是|唱|[:：=])\s*(?P<name>[^\n,，;；。]+?)(?=[\n,，;；。]|$)')]


def one_staff(said, fused, out):
    """who is on one staff of one system, written out:
        page 8 system 2 staff 3 is T        (第 8 頁第 2 系統第 3 行是 T)
    systems and staves are counted from 1, down the page and down the system. The other staves stay as they are.
    -> ([what was understood], [what could not be placed], the answer without them)"""
    told, bad = [], []

    def take(m):
        page, system, staff = (int(m.group(k)) for k in ('page', 'system', 'staff')); name = staff_name(m.group('name'))
        if not NAME.match(name):                # in other words (男高音): left to the model, which writes the name in the short form
            return m.group(0)
        slot, why = playing_order.named(f'page {page} system {system} bar 1', fused['systems'], ())
        s = next((s for s in fused['systems'] if slot and places.slot(s) == slot.rpartition('.b')[0]), None)
        if s is None or not 1 <= staff <= len(s['staves']):
            bad.append(why or f'system {system} of page {page} has {len(s["staves"])} staves, not {staff}'); return ' '
        here = out.setdefault('systems', {}).setdefault(places.slot(s), {}); here.pop('every', None)
        row = here.get('staves') or [None] * len(s['staves'])
        here['staves'] = row[:staff - 1] + [name] + row[staff:]
        if staff - 1 in here.get('blank', ()):
            here['blank'] = [k for k in here['blank'] if k != staff - 1]
        told.append(f'page {page} system {system} staff {staff} -> {name}'); return ' '
    for pat in _STAFF:
        said = pat.sub(take, said)
    return told, bad, said


class _Both:
    """a match whose number is in either of two groups"""
    def __init__(self, m):
        self.m = m

    def group(self, k):
        return (self.m.group('n') or self.m.group('n2')) if k == 'n' else \
            (self.m.group('nth') or self.m.group('nth2')) if k == 'nth' else self.m.group(k)


def systems_meant(r, voices):
    """the systems (by index) one correction of a layout is about"""
    ids, where = questions.layout_ids(voices); lay = next((i for k, i in ids.items() if r['layout'].strip() in (i, k)), None)
    pages, nums = numbers(r.get('pages')), numbers(r.get('systems'))
    return [si for p, ss in where.items() for num, si, i in ss if i == lay and (pages is None or p in pages) and (nums is None or num in nums)]


def laid_over(renames, voices):
    """where two corrections of one answer are about the same system: which one holds there -> [what the user is told]. (They are laid
    down in this order; written_out puts one about certain systems after the one about every system of the layout.)"""
    line = lambda r: f'"{r["layout"].strip()}{" p" + r["pages"].strip() if r.get("pages") else ""}{" s" + r["systems"].strip() if r.get("systems") else ""}: ..."'
    part = lambda r: bool(r.get('pages') or r.get('systems')); told = []
    numbered = {si: f'page {v["page"]} system {n}' for si, (v, n) in enumerate(zip(voices['systems'], questions.numbers_down(voices['systems'])))}
    for i, r in enumerate(renames):
        for q in renames[:i]:
            both = [si for si in systems_meant(r, voices) if si in systems_meant(q, voices)]
            if both and any(r['names']) and any(q['names']):
                told.append(f'{", ".join(numbered[si] for si in both)}: the staves named in {line(r)} hold over {line(q)}, '
                            + ('which is about every system of the layout, whichever was written first' if part(r) and not part(q) else 'which was written before it'))
    return told


def place_rename(r, voices, out):
    """one correction of what the staves of a layout are -> answers.json "systems", system by system. Said of every system the
    program read alike, it is kept with that reading ("every"): questions.py asks about one that turns up later.
    -> (what was understood, None) or (None, why it could not be placed)"""
    ids, where = questions.layout_ids(voices)
    key = next((k for k, i in ids.items() if i == r['layout'].strip() or k == r['layout'].strip()), None)
    if key is None:
        return None, f'no layout "{r["layout"]}"'
    if r.get('either'):
        w = r['either']
        return None, (f'"{" ".join(w)}" can be the name of one staff, or of {len(w)}, and layout {ids[key]} has {len(w)} staves. For {len(w)} staves put commas between them: '
                      f'"{ids[key]}: {", ".join(w)}"; for one, say which: "{ids[key]}: 1={" ".join(w)}"')
    names = [n and staff_name(n) for n in r['names']]; now = [questions.now_named(x) for x in next(v['staves'] for v in voices['systems'] if questions.layout_key(v['staves']) == key)]
    if len(names) != len(key.split()):
        return None, (f'layout {ids[key]} "{key}" has {len(key.split())} staves, the answer names {len(names)} '
                      f'({", ".join(n or "?" for n in names)}): say what each staff is, top to bottom, two voices on one staff as "S+A"')
    pages, nums = numbers(r.get('pages')), numbers(r.get('systems')); hit = systems_meant(r, voices)
    if not hit:
        return None, f'no system with layout {ids[key]} "{key}" on page(s) {r.get("pages") or "any"}, system(s) {r.get("systems") or "any"}'
    if not any(names):
        return f'layout {ids[key]} "{key}": no staff is named in the answer, all stay as they were taken: {" | ".join(now)}', None
    vs = voices['systems']
    reads = lambda v: v.get('layout_read')
    blank = [k for k, n in enumerate(names) if n is None or k in r.get('unnamed', ())]
    whole = {reads(vs[si]) for si in hit if pages is None and nums is None and all(sj in hit for sj, v in enumerate(vs) if reads(v) == reads(vs[si]))}
    for si in hit:
        here = out.setdefault('systems', {}).setdefault(places.slot(vs[si]), {}); here.pop('every', None)
        here.pop('blank', None); old = here.get('staves') or [None] * len(names)
        here.update(staves=[n or o for n, o in zip(names, old)], **(dict(every=reads(vs[si])) if reads(vs[si]) in whole and reads(vs[si]) else {}), **(dict(blank=blank) if blank else {}))
    stays = {k: ' / '.join(dict.fromkeys(out['systems'][places.slot(vs[si])]['staves'][k] or now[k] for si in hit)) for k in blank}
    rows = ''.join(f'\n    staff {k + 1}: ' + (f'not named in the answer, it stays as it was taken: {stays[k]}' if k in stays else f'{now[k]} -> {n}' if n != now[k] else f'{n}, as before')
                   for k, n in enumerate(names))
    scope = 'every system' if pages is None and nums is None else \
        ', '.join(f'page {vs[si]["page"]} system {next(n for n, sj, _ in where[vs[si]["page"]] if sj == si)}' for si in hit)
    return f'layout {ids[key]} "{key}" ({scope}) -> {" | ".join(n or stays[k] for k, n in enumerate(names))}{rows}', None


def nothing_of(ans, options, bars=False):
    """has the model made nothing at all of an answer, neither a setting nor a yes nor a part it did not understand? (That a voice
    is sung is nothing where the user speaks of certain bars: what was said of them is lost)"""
    return not (ans['confirmed'] or ans['unclear'] or ans['renames'] or any(x.get('sound') for x in ans.get('percussion') or []) or any((ans.get('settings') or {}).values())
                or set(ans['reading_options']) - set(options) or set(options) - set(ans['reading_options'])
                or any(v['kind'] not in (('not mentioned', 'sung') if bars else ('not mentioned',)) or v.get('group') or v.get('timbre') or v.get('bars') and not bars for v in ans['voices']))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('said'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--timeout', type=int, default=600)
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    fused = playing_order.with_rests(BAR.rules(work), questions.answers_in_force(a.job, work)); voices = json.load(open(os.path.join(work, 'voices.json')))
    qp = os.path.join(work, 'questions.json')
    pp = os.path.join(work, 'percussion.json')
    percussion = [i['name'] for i in json.load(open(pp)).get('instruments', [])] if os.path.exists(pp) else []
    qs = json.load(open(qp)) if os.path.exists(qp) else []
    text = reading(fused, voices, qs, percussion)
    known = set(voices['voices'])
    # an answer whose place is not the same now (places.py) is held apart: what the user says now is not laid over it
    out, lost = places.in_force(questions.load_answers(a.job), work); held, unread = questions.read_answers(a.job)
    state = '\n'.join(f'- {n}: kind "{v["kind"]}", group "{v.get("group", "")}", bars "{v.get("bars", "")}", timbre "{v.get("timbre", "")}"'
                      for n, v in (out.get('voices') or {}).items()) or '(none)'
    for v in (out.get('voices') or {}).values():       # the same form as what is stored below
        v['timbre'] = '' if v['kind'] == 'rhythm without pitch' else v.get('timbre') or ''
    out['reading_options'] = sorted(out.get('reading_options') or [])
    state_of = lambda: json.dumps([out.get('voices') or {}, out.get('systems') or {}, out.get('swaps') or {}, out.get('notes') or {}, out.get('joins') or [], out.get('order') or {}, out.get('rests') or {}, out['reading_options'], out.get('settings') or {}, out.get('timbres') or {}], sort_keys=True)
    before = state_of(); was = places.entries(out); earlier = copy.deepcopy(out)
    aside_told, aside_bad, said = set_aside(a.said, fused, out)
    join_told, join_bad, said = joined_systems(said, fused, out, questions.image_tops(work))
    rest_told, rest_bad, said = playing_order.take_rests(said, fused['systems'], out)
    order_told, order_bad, said = playing_order.take(said, fused['systems'], out)
    order_told, order_bad = rest_told + order_told, rest_bad + order_bad
    part_told, part_bad, said = names_over.take(said, fused['systems'], voices, out, staff_name, NAME.match)
    staff_told, staff_bad, said = one_staff(said, fused, out); staff_told, staff_bad = part_told + staff_told, part_bad + staff_bad
    bar_told, bar_bad, said = bar_changes(said, fused, voices, out)
    bar_told, bar_bad = aside_told + join_told + order_told + staff_told + bar_told, aside_bad + join_bad + order_bad + staff_bad + bar_bad
    written, rest = written_out(said, voices); unasked = {}
    if (written or bar_told or bar_bad) and not re.search(r'\w', rest):
        # all of the answer is corrections written out: nothing is left for the model to read
        ans = dict(voices=[], renames=[], reading_options=out['reading_options'], settings={}, confirmed=False, unclear=[])
    else:
        ans = guide.ask(a.host, a.model, PROMPT.replace('{reading}', text).replace('{state}', state).replace('{said}', rest.strip())
                        .replace('{options}', ', '.join(out['reading_options']) or 'none')
                        .replace('{settings}', '\n'.join(f'  "{k}" (now: {questions.setting(out, k) or d.get("shown", "")}): {d["about"]}'
                                                          + (f'. One of: {", ".join(d["values"])}' if d['values'] else '') for k, d in questions.SETTINGS.items()))
                        .replace('{known}', '\n'.join(f'  "{k}": {d}' for k, d in omr.SWITCHES.items())),
                        a.timeout, SCHEMA, None, 3000)
        ans['settings'], unasked = settings_said(ans.get('settings'), rest)
        if ans['renames'] and OF_BARS.search(rest) and not any(v.get('bars') and v['kind'] not in ('sung', 'not mentioned') for v in ans['voices']):
            # it names bars, and a whole system was made of it: said of a part of one, it is read once more
            ans['renames'], ans['unclear'] = [], [rest.strip()]
            ans['voices'] = [v for v in ans['voices'] if not v.get('bars')]
        astray = [r for r in ans['renames'] if place_rename(r, voices, copy.deepcopy(out))[1]]
        if astray and rest.strip() not in ans['unclear']:
            # a layout that is not there, or has another number of staves: what was said may be of one staff
            ans['renames'] = [r for r in ans['renames'] if r not in astray]; ans['unclear'].append(rest.strip())
        if any(other_than_said(r['names'], rest) or elsewhere(numbers(r.get('pages')), numbers(r.get('systems')), rest) for r in ans['renames']):
            ans['renames'], ans['unclear'] = [], [rest.strip()]
        if ans['renames'] and one_row(rest) and not OF_BARS.search(rest):
            # it speaks of one staff, and a whole system was made of it: read as what it says of that staff
            ans['renames'], ans['unclear'] = [], [rest.strip()]
        if nothing_of(ans, out['reading_options'], bool(OF_BARS.search(rest))):          # and it does not say so itself
            ans['unclear'] = [rest.strip()]
        if ans['unclear']:
            told, ans['unclear'] = in_forms(ans['unclear'], rest.strip(), qs, fused['systems'], voices, out,
                                            lambda prompt, schema: guide.ask(a.host, a.model, prompt, a.timeout, schema, None, 1000))
            bar_told += told
            if astray and rest.strip() in ans['unclear']:        # no: then the user is told why it could not be placed
                ans['unclear'].remove(rest.strip()); ans['renames'] += astray
        for r in ans['renames']:        # the model repeats the name a staff has where the user says nothing of it: that is told as it is
            key = next((k for k, i in questions.layout_ids(voices)[0].items() if r['layout'].strip() in (k, i)), None)
            row = next((v['staves'] for v in voices['systems'] if questions.layout_key(v['staves']) == key), [])
            r['unnamed'] = [k for k, (n, x) in enumerate(zip(r['names'], row)) if x['role'] in ('voice', 'keyboard') and staff_name(n) == questions.now_named(x)
                            and not speaks_of(questions.now_named(x), rest)]
    # what the user wrote out stands; the model's reading of the rest does not touch those layouts
    ans['renames'] = written + [r for r in ans['renames'] if r['layout'] not in {w['layout'] for w in written}]
    if os.environ.get('CSA_DEBUG'):
        print(json.dumps(ans, ensure_ascii=False, indent=1), file=sys.stderr)
    out.setdefault('said', []).append(a.said)
    kinds = out.setdefault('voices', {}); groups = collections.defaultdict(list); unp = []
    for v in ans['voices']:        # what the new answer says is laid over the settings so far, field by field
        if v['voice'] not in known:
            continue
        old = kinds.get(v['voice']) or dict(kind='as read', group='', bars='', timbre='')
        said_kind = v['kind'] != 'not mentioned'
        new = dict(kind=v['kind'] if said_kind else old['kind'], group=v.get('group') or old.get('group', ''),
                   bars=(v.get('bars') or '') if said_kind else old.get('bars', ''), timbre=v.get('timbre') or old.get('timbre', ''))
        if new['kind'] == 'rhythm without pitch':
            new['timbre'] = ''
        if new != dict(kind='as read', group='', bars='', timbre=''):
            kinds[v['voice']] = new
    for name, v in kinds.items():
        if v.get('group'):
            groups[v['group']].append(name)
        if v['kind'] == 'rhythm without pitch':
            unp.append(name + (':' + v['bars'] if v['bars'] else ''))
    out['groups'] = dict(groups); out['unpitched'] = ','.join(unp)
    out['timbres'] = {**{k: t for k, t in (out.get('timbres') or {}).items() if k not in kinds}, **{n: v['timbre'] for n, v in kinds.items() if v.get('timbre')}}
    placed = list(bar_told)
    ans['unclear'] += ['NOT APPLIED: ' + b for b in bar_bad]
    for r in ans['renames']:
        told, why = place_rename(r, voices, out)
        if told:
            placed.append(told)
            for n in r['names']:            # an instrument the user named sounds as that instrument, where the name is one
                if staff_name(n).startswith('instrument:'):
                    try:
                        gm.program(staff_name(n)[11:]); out['timbres']['instrument'] = staff_name(n)[11:]
                    except ValueError:
                        pass
        else:
            ans['unclear'].append('NOT APPLIED: ' + why)
    placed += laid_over(ans['renames'], voices)
    then = dict(voices, systems=[dict(v, staves=row) for v, row in zip(voices['systems'], was_is.rows_of(fused['systems'], voices, out))])
    placed += [f'{x}. This came with the answer: the run stops for it once' for x in questions.clashes(out, then)]
    placed += [f'{x}. This was so before the answer too: the run does not stop for it' for x in questions.clashes(out, then, stood=True)]
    for x in ans.get('percussion') or []:
        if x['staff'] in percussion and x['sound']:
            out['timbres'][x['staff']] = x['sound']; placed.append(f'percussion staff {x["staff"]} sounds as {x["sound"]}')
    out['reading_options'] = sorted(set(ans['reading_options']) & set(omr.SWITCHES))
    ans['unclear'] += [f'setting {b}' for b in questions.take_settings(out, ans.get('settings'))]
    ans['unclear'] += [f'NOT APPLIED: {k} = {v}, which the answer does not speak of' for k, v in unasked.items() if v != questions.setting(out, k)]
    changes = was_is.lines(earlier, out, fused['systems'], voices)      # in the bar numbers the answer was given in
    anew = playing_order.rests_done(fused, out)          # the last thing done: every number above is one of the old count
    placed += [anew] if anew else []
    now = places.entries(out)
    places.given_again(work, [k for k in now if k not in was or now[k][0] != was[k][0]])
    # an answer that changes settings is shown back before the run goes on: only a bare "yes" confirms
    changed = state_of() != before
    out['confirmed'] = bool(ans['confirmed']) and not ans['unclear'] and not changed
    out['unclear'] = ans['unclear']
    places.with_these(out, held, lost)
    dump_atomic(answer_form.put_back(out, unread), os.path.join(os.path.dirname(os.path.abspath(a.job)), 'answers.json'), ensure_ascii=False, indent=1)
    print('Understood from your answer:')
    for name in voices['voices']:
        v = kinds.get(name)
        print(f'  {name}: ' + (f'{v["kind"]}' + (f', group "{v["group"]}"' if v['group'] else '') + (f', bars {v["bars"]}' if v['bars'] else '')
                               + (', sounds as a drum' if v['kind'] == 'rhythm without pitch' else f', sounds as {v.get("timbre") or "piano (default)"}')
                               if v else 'as read (not mentioned)'))
    for told in placed:
        print('  ' + told)
    for w in out['reading_options']:
        print(f'  also looked for when reading the pages: {omr.SWITCHES[w]} ({w})')
    for k, d in questions.SETTINGS.items():
        print(f'  {k}: {questions.setting(out, k) or d.get("shown", "")}' + ('' if (out.get('settings') or {}).get(k) else ' (default)'))
    for u in ans['unclear']:
        print(f'  NOT understood: {u}')
    print('What this answer changes (before -> now):')
    for c in changes or ['nothing']:
        print('  ' + c)
    for w in still_open(fused, out):
        print(f'  STILL OPEN: {w}')
    print('  confirmed: go on' if out['confirmed'] else '  settings changed: check the lines above, then run with --go, or answer again' if changed
          else '  not confirmed yet: run with --go when this is right, or answer again')


if __name__ == '__main__':
    main()
