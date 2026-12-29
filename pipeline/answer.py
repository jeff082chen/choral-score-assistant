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
import argparse, collections, copy, http.client, json, os, re, sys, urllib.error
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import answer_form, as_read, bar_counts, breves, fermata, gm, guide, leave_out, names_over, note_edits, omr, places, playing_order, questions, rules, system_cuts, tempos, was_is
from jsonio import dump_atomic  # noqa: E402
from said import NAME_HERE, as_said, elsewhere, every_staff, number_words, one_row, other_than_said, settings_said, speaks_of, stand_in, without_stand_ins  # noqa: E402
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
  leave out bars A-B                         these bars are not to be played at all, any time
  before bar A rest N bars                   N bars of rest stand before bar A
  after bar A rest N bars
  bar A is N bars of rest                    the bar read as bar A is the sign for N bars of rest itself
  V sings bars A-B only the Nth time         voice V sings those bars only one of the times they are played ("the last time"; "the
                                             1st and 3rd time"); V by its short name, as below; several: S, A
                                             "not the first time, only from the second" is "only the 2nd time" where they are played
                                             twice, and "not the second time" is "only the 1st time" there.
                                             One bar is "bar 13", not "bars 1-13"
  V sings bars A-B every time                only if the user takes such a limit back
  page P system S staff K is {name}            who is on one staff of one system, all counted from the top; for the bottom staff K is
                                             the word last, for any other its number. {name}: a voice by its
                                             short name (女高音 S, 次女高音 Mz, 女低音 A, 男高音 T, 男中音 Bar, 男低音 B;
                                             soprano S, mezzo Mz, alto A, tenor T, baritone Bar, bass B; S Solo; T+B for two on one staff; T2 only if the user says second tenor), piano, an instrument, or skip
                                             Two staves: "page 5 system 3 staff 2 is T, page 5 system 3 staff 3 is A"
  page P system S staff K bars A-B are {name}  who sings a part of that staff (only bar A: "bar A is {name}")
Add ", with repeats" behind a jump only if the user says the repeats are taken again after it. A bar may also be named as
"page 2 system 3 bar 1" if the user does so. Bar numbers come from the user's words, or from the questions below where the
user plainly answers one of them. Never work out or guess a number: if one is missing, or the part speaks of something else
(who sings without saying which page, system and staff, single notes, tempo, words), its form is "".

The questions the user was asked:
{questions}

The whole answer: "{said}"

Its parts:
{parts}

Return JSON "forms": for every part its number and its form.'''.replace('{name}', NAME_HERE)


def in_forms(parts, said, qs, systems, voices, out, ask, anew=None):
    """the parts of an answer the settings have no place for, read once more as sentences about the playing order and bars of
    rest and who is on a staff: the model writes them in the forms the user could have written, and those are read as if the user had. A form that is
    not one, or that names a bar or a voice neither the user nor a question named, is not used.
    -> ([what was understood], [the parts still not understood, with the reason where one was understood and cannot be done])"""
    notes = [q['note'].replace(playing_order.COUNTED, '').strip() for q in qs if q['kind'] in ('playing order', 'bars of rest', 'who sings', 'bar length')]
    beats = re.compile(r'\b\d+(?:\.\d+)? beats? long').sub         # a length is no bar
    known = number_words(said) | said_places(said)['time'] | {int(x) for n in notes for ab in re.findall(r'\bbars? (\d+)(?:-(\d+))?|repeat (\d+)-(\d+)|only the (\d+)(?:st|nd|rd|th) time|page (\d+) system (\d+) staff (\d+)', n) for x in ab if x} | {int(x) for q in qs if q['kind'] == 'bar length' for x in [*re.findall(r'\d+', beats('', q['note'].split('answer "')[1].split('"')[0])), *(q.get('look') or [])]}
    forms_known = FORMS.replace('Add ", with repeats"', breves.FORM + 'Add ", with repeats"') if any(q['kind'] == 'bar length' for q in qs) else FORMS
    got = ask(forms_known.replace('{questions}', '\n'.join('- ' + n for n in notes) or '(none)').replace('{said}', said)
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
        late = system_cuts.later(form, systems, anew or {})[0]
        if late:          # a bar the user named in words: nothing is laid down for it
            told += [f'"{p}" -> {t}' for t in late]; continue
        a, bad, rest = playing_order.take_rests(form, systems, trial)
        e, bad5, rest = breves.take(rest, systems, trial)
        b, bad2, rest = playing_order.take(rest, systems, trial); f, bad6, rest = leave_out.take(rest, systems, trial); b, bad2 = e + b + f, bad5 + bad2 + bad6
        d, bad4, rest = names_over.take(rest, systems, voices, trial, staff_name, NAME.match)
        c, bad3, rest = one_staff(rest, dict(systems=systems), trial); c, bad3 = d + c, bad4 + bad3
        named = {int(x) for x in re.findall(r'\d+', beats('', re.sub(r'x\s*\d+', '', form)))}       # how often and how long are shown back, the bars are checked
        unsure = {x for q in qs for x in q.get('look') or []} & ({n for n, k in enumerate(playing_order.slots(systems), 1) if (trial.get('lengths') or {}).get(k) == breves.LONG} if e else set()) - number_words(said)      # bars to look at on the page (breves.alone): made longer only in the user's own words
        sure = not re.search(r'\w', rest) and named <= known | {last} and not named & unsure and as_said(form, said, notes) and breves.in_words(form, said) and not stand_in(form) and (whole or not re.search(r'(?i)\bstaff\b', form))
        if (a or b or c) and not (bad or bad2 or bad3) and sure:
            out.clear(); out.update(trial); told += [places.Told(f'"{p}" -> {t}', **vars(t) if isinstance(t, places.Told) else {}) for t in a + b + c]
        else:
            left.append(p + (f' (read as "{form}": {"; ".join(bad + bad2 + bad3)})' if sure and (bad or bad2 or bad3) else ''))
    return told, left


def reading(fused, voices, qs, percussion=()):
    ids, where = questions.layout_ids(voices)
    count = collections.Counter(i for ss in where.values() for _, _, i in ss)
    L = [f'Voices: {", ".join(voices["voices"])}', 'Layouts (staves top to bottom; v: voice, k: keyboard, i: instrument, s: skipped):']
    L += [f'- {i}: "{k}" ({len(questions.layout_staves(k))} staves, {count[i]} systems)' for k, i in ids.items()]
    L += ['Systems page by page, top to bottom: ' + '; '.join(f'page {p}: {" ".join(i for _, _, i in ss)}' for p, ss in where.items())]
    words = collections.Counter(); n = collections.Counter()
    for v in voices['systems']:
        for x, e in zip(v['staves'], (v.get('evidence') or {}).get('staves') or []):
            for name in x['voices']:
                n[name] += 1; words[name] += bool(e.get('lyrics'))
    L += ['Staves with words under them: ' + ', '.join(f'{v} {words[v]} of {n[v]} systems' for v in voices['voices'])]
    if percussion:
        L += ['One-line percussion staves: ' + ', '.join(percussion)]
    qs = [q for q in qs if not rules.informs(q)]
    if qs:
        L += ['Open questions:'] + [f'- page {q["page"]}: {q["note"]}' for q in qs]
    return '\n'.join(L)


def without_article(name):
    """a name with "a" or "an" before it: "an Alto" -> "Alto". A capital A is the alto and never an article before what goes with the name of a voice
    (A Solo, A 1, A div., A & T); a small a is one only before a word that is a name by itself. -> the name; None where "A Tenor"
    can be a tenor, or an alto and a tenor; '' where what follows says something else (A only): that is for the model to read"""
    import voices as V
    m = re.fullmatch(r'(an?|An?|AN)\s+(.+)', name.strip(), re.S)
    if not m:
        return name
    word, rest = m.groups(); alone = staff_name(rest)
    if word != 'A' and word != 'a':
        return rest
    if alone == 'piano' or alone.startswith('instrument'):
        return rest
    if re.match(r'(?i)[\d+&/]|(?:and|solo|soloist|lead|div|divisi|unis|unisono|I{1,2}|[SATB]\d?)(?![A-Za-z])|\((?:div|unis)[^()]*\)$', rest):
        return name
    return rest if word == 'a' else None if V.label_voices(rest) or re.match(r'(?i)(?:ensemble ?)?(?:wo)?men\b', rest) else ''


JOINS = r'\s*(?:\+|&|/|,|、|\band\b|和|與|与|及)\s*'


def staff_name(text):
    """a name the answer gives a staff, in the form questions.role_of reads: "Soprano and Alto" -> "S+A",
    "Tenor Solo" as it is, "piano", "instrument:double bass", "skip" """
    import voices as V
    t = questions.solo_as_printed(' '.join(str(text).split()))
    t = re.sub(r'(?i)(?<=[\w.])[\s,(]+(?:div(?:isi)?|unis(?:ono)?)\b\.?\)?$', '', t); low = t.lower()          # A div.: the altos, however many lines they have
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
    if len(parts) > 1 and None in known and any(known):         # Tenor / Horn: the voice, as beside a staff (voices.voice_beside)
        return '+'.join(v for k in known for v in k or ())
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
    t = re.sub(r'(?<=[A-Za-z.]) ?\b(II|I)\b', lambda m: f' {len(m.group(1))}', questions.solo_as_printed(' '.join(text.split()))); low = t.lower(); alone = re.sub(r'(?i)\b(?:solo(?:ist)?|lead)\b\.?', ' ', t); found = V.label_voices(t)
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
        pages 6-11 L2: Desc, S, A, T, B             layout L2 on those pages (第 6-11 頁 L2：), as "L2 p6-11:"
        'v:S v:A k: k:' is T B piano piano          the layout quoted as it is shown
        L3: 1=S, 2=?, 3=T                           staff by staff, as questions.md writes it out; one left out, empty or "?" is not named
    -> ([rename entries as the model gives them], the answer without them)"""
    ids, _ = questions.layout_ids(voices); own = {questions.now_named(x) for v in voices['systems'] for x in v['staves']} | set(voices['voices'])
    said = re.sub(r'(?im)(?:(?<![A-Za-z])p(?:ages?)?\.?\s*(\d+(?:\s*[-–~,]\s*\d+)*)|第\s*(\d+(?:\s*[-–~到至,、]\s*\d+)*)\s*頁)\s*的?\s*,?\s*(L\d+)(?=(?:\s+s(?:ystems?)?\.?\s*\d[\d\s,-]*)?\s*(?:[:：=]|->|→))', _pages_behind, said)
    said = on_one_line(said, {i: len(questions.layout_staves(k)) for k, i in ids.items()}, own); found = []

    def take(m):
        lay = m.group('id') or next((i for k, i in ids.items() if k == ' '.join(m.group('key').split())), None)
        if lay is None or lay not in ids.values():
            return m.group(0)
        n = len(questions.layout_staves(next(k for k, i in ids.items() if i == lay)))
        body = m.group('names').strip()
        names, either = rows_named(body, n, own)
        if names is None and not either:
            return m.group(0)               # not in the form: left to the model, which tells what it cannot place
        found.append(dict(layout=lay, names=names or [], pages=m.group('pages') or '', systems=m.group('systems') or '', **(dict(either=either) if either else {})))
        return ' '
    scope = r'(?:\s+p(?:ages?)?\.?\s*(?P<pages>\d+(?:\s*[-,]\s*\d+)*))?(?:\s+s(?:ystems?)?\.?\s*(?P<systems>\d+(?:\s*[-,]\s*\d+)*))?'
    names = r'(?P<names>[^\n;；。]+?)(?:\.(?=\s|$)|(?=[\n;；。]|$))'
    q0, q1 = '[\'"‘“「]', '[\'"’”」]'
    rest = re.sub(r'(?<![A-Za-z0-9])(?P<id>L\d+)' + scope + r'\s*(?:[:：=]|->|→)\s*(?P<key>)' + names, take, said)
    rest = re.sub(q0 + r'(?P<key>[vkis]:[^\'"’”」]*)' + q1 + '(?P<id>)' + scope + r'\s*(?:is|are|[:：=]|->|→|是|改成)\s*' + names, take, rest)
    return sorted(found, key=lambda r: bool(r['pages'] or r['systems'])), rest       # what is said of one system holds over what is said of all, in any order


def _pages_behind(m):
    """the pages written before the layout, put behind it: "pages 6-11 L2" -> "L2 p6-11\""""
    return f'{m.group(3)} p{re.sub("[–~到至]", "-", m.group(1) or m.group(2)).replace("、", ",")}'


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
    rest = re.sub(r'(?i)(?<![A-Za-z0-9])(p\d+\.s\d+)\s*[:：=]\s*([^\n;；。]+?)(?:\.(?=\s|$)|(?=[\n;；。]|$))', take, said)
    return told, bad, rest


def still_open(fused, out):
    """the systems left out of the piece that no answer has settled yet, each with the form that settles it: an answer in
    other words is not read as one about them, and must not look as if it had been"""
    done = out.get('systems') or {}
    return [f'page {x["page"]} system {x["system"] + 1} is still left out of the piece, and this answer does not settle it. '
            f'If it is music of the piece, answer "{s}: " and what each staff is (as "{s}: S"); if not, "{s}: skip"'
            for x in fused.get('set_aside') or [] for s in [questions.slot_of(x)] if s not in done]


def put_in_with(here, a, b, tops):
    """what goes into the system that systems a and b of a page (from 1) are put together to, where a staff of it was not found in the picture but added by a
    reading program -> a sentence, or ''. here: the systems of the page; tops: the staves found on the page. A system that
    holds added staves only is named by no answer: fuse.hand_joined puts it in by where it stands, though the user did not name it"""
    seen = [tops.index(st['top']) for s in here[a - 1:b] for st in s['staves'] if st['top'] in tops]
    if not seen:
        return ''
    first, last = min(seen), max(seen); at = {st['top']: st for s in here for st in s['staves']}
    added = lambda st: st['top'] not in tops; mid = lambda st: st.get('y', st['top'])
    edge = lambda k: mid(at[tops[k]]) if tops[k] in at else tops[k] + 2 * next(iter(at.values())).get('spacing', 0)
    lo, hi = edge(first - 1) if first else float('-inf'), edge(last + 1) if last + 1 < len(tops) else float('inf')
    too = [n for n, s in enumerate(here, 1) if n not in (a, b) and all(added(st) and lo < mid(st) < hi for st in s['staves'])]
    parts = {n: here[n - 1]['staves'] for n in sorted((a, b, *too))}; new = {n: [k for k, st in enumerate(sts, 1) if added(st)] for n, sts in parts.items()}
    of = lambda n, ks: f'sta{"ff" if len(ks) == 1 else "ves"} {", ".join(map(str, ks))} of system {n}'
    if not any(new.values()):
        return ''
    return (' As read here, these staves go into it, from the top: ' + '; '.join(of(n, range(1, len(sts) + 1)) for n, sts in parts.items())
            + '. Not found in the picture, but added by a reading program: ' + '; '.join(of(n, ks) for n, ks in new.items() if ks)
            + ''.join(f'. System {n} goes in too, though you did not name it: it has no staff that was found in the picture, and it stands next to them. Please check on the page that it belongs there' for n in too) + '.')


def joined_systems(said, fused, out, tops, anew=None):
    """Two systems of a page that are one system (the line that joins their staves was not seen), written out:
        page 5 systems 1+2 are one system       (also p5 s1+2: one system; 第 5 頁第 1、2 系統是同一個系統)
    systems are counted from 1 down the page as the reading shows them now. Kept in answers.json "joins" by the
    staves they hold, as the image detector found them (tops: questions.image_tops; "p5.st0-5": the staves of page 5
    from the first to the sixth are one system), which stay the same when the systems are found otherwise.
    anew: takes {page: the first of its systems (from 1) that is another one with this answer} (system_cuts.later)
    -> ([understood], [not placed], the answer without them)"""
    told, bad = [], []

    def take(m):
        page, a, b = int(m.group('page')), int(m.group('a')), int(m.group('b'))
        here = [s for s in fused['systems'] if s['page'] == page]
        if b != a + 1 or not 1 <= a < len(here):
            bad.append(f'page {page} systems {a}+{b}: ' + (f'page {page} has {len(here)} systems as read here' if b == a + 1
                                                         else 'only a system and the one right under it can be put together'))
            return ' '
        places.fits_no_more(out, page, fused)
        joins = questions.staves_joined(here[a - 1], here[b - 1], tops)
        if joins is None:
            bad.append(f'page {page} systems {a}+{b}: no staff of them is one the page image shows')
            return ' '
        low = here[b - 1]['staves'][0]['top']; mine = f'p{page}.st{tops[page].index(low)}' if low in tops.get(page, []) else None
        more = ''
        if mine in (out.get('cuts') or []):           # an answer cut them: that is taken back, and they are one as before
            out['cuts'].remove(mine)
        else:
            out['joins'] = sorted(set(out.get('joins') or []) | {joins}); more = put_in_with(here, a, b, tops.get(page, []))
        gone = places.of_page_gone(out, page); system_cuts.from_here(anew, page, a)
        told.append(f'page {page}: systems {a} and {b} are one system (joined by your answer).{more}{system_cuts.uneven(a, b, here[a - 1]["ncol"], here[b - 1]["ncol"])} {system_cuts.NAMES_LATER}'
                    + (f'; {gone} earlier answers about places on this page are taken back, say them again if they still hold' if gone else ''))
        return ' '
    num = r'(?:s(?:ystems?)?\.?\s*)?'
    rest = re.sub(r'(?i)p(?:ages?)?\.?\s*(?P<page>\d+)\s*[,:]?\s*s(?:ystems?)?\.?\s*(?P<a>\d+)\s*(?:\+|&|and)\s*' + num
                  + r'(?P<b>\d+)\s*[:=]?\s*(?:are|is)?\s*(?:one|the same|a single)\s+system', take, said)
    rest = re.sub(r'第\s*(?P<page>\d+)\s*頁\s*[,，的]?\s*第?\s*(?P<a>\d+)\s*(?:[、,，+和與跟]|以及)\s*第?\s*(?P<b>\d+)\s*(?:個)?系統\s*(?:是|為|應該是|合併成|合併為|併成)?\s*(?:同一個|同一|一個)\s*系統', take, rest)
    return told, bad, rest


def bar_changes(said, fused, voices, out, trying=False):
    """Corrections written out for a place inside a system, where voices change staff:
        bar 29: T, B, piano, piano        (also b29, m. 29, 第 29 小節)
    what the staves of the system that holds bar 29 are from that bar to its end; bars are counted from 1 at the
    first bar of the piece, as the questions list them. -> ([what was understood], [what could not be placed],
    the answer without them). trying: only whether it is taken counts, not the words"""
    fb = questions.first_bars(fused); told, bad = [], []; later, tied_now = note_edits.Later(), note_edits.Ties()

    def works(line):
        """whether a line is taken and does something, behind all of this answer"""
        t, b, rest = bar_changes(line, fused, voices, copy.deepcopy(out), trying=True)
        return bool(t) and not b and not re.search(r'\w', rest)

    def offer(lead, lines, tail='', other=''):
        """a line to copy in a reply, between quotation marks: the first of these that would be taken; `other` where none is"""
        return '' if trying else later(lambda: next((f'{lead}"{x}"{tail}' for x in lines() if works(x)), other))
    no = playing_order.numbers(fused['systems']); every = playing_order.slots(fused['systems'])

    def system_of(n):
        si = next((i for i in range(len(fb) - 1, -1, -1) if fb[i] <= n), None)
        if si is None or n > len(every):
            bad.append(f'no bar {n} in this piece (it has {len(every)} bars as counted here)'); return None, None
        if n not in no[si]:
            bad.append(f'bar {n} is a bar of rest an answer put in: nothing can be changed there'); return None, None
        return si, fused['systems'][si]

    def keyboard(si, col):
        """the staves of a system that are a keyboard's in bar col, from the top"""
        s = fused['systems'][si]; row = [dict(role=r['role'], voices=r['voices']) for r in voices['systems'][si]['staves']]
        questions.apply_answers([row], [s], out)
        return [k for k, x in enumerate(row) if questions.role_at(x, col, 0)['role'] == 'keyboard']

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

    def sounding(s, k, col, on):
        """the notes staff k has at a moment, which a note counted on the whole staff is"""
        return ' '.join(note_edits.name(p) for e in BAR.adopted(s['staves'][k]['bars'][col]) if not e['rest'] and F(e['onset']) == on for p in e['pitches'])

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
        told.append(f'bar {n} from staff note {nth} of staff {k + 1} (beat {on + 1}, {sounding(s, k, col, on)}) to the end of the bar: {text} (the notes go to them the other way round)')
        return ' '
    nth_ = r'(?:\s*(?:,?\s*(?:from\s+)?(?:staff\s+)?notes?\s*(?P<nth>\d+)|從?\s*(?:整行的?)?\s*第\s*(?P<nth2>\d+)\s*個?音符?(?:開始|起)?))?'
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
            where = f', staff note {nth} of staff {k + 1} (beat {on + 1}, {sounding(s, k, col, on)})'
        at = f'b{col}' + (f'@{on}' if on else ''); here = out.setdefault('systems', {}).setdefault(places.slot(s), {})
        here['changes'] = [c for c in here.get('changes') or [] if c['from'] != at] + [{'staff': k, 'from': at, 'voices': t} for k, t in enumerate(names)]
        told.append(places.Told(f'from bar {n}{where} to the end of its system (page {s["page"]}, bars {fb[si]}-{(fb + [len(every) + 1])[si + 1] - 1}) -> {" | ".join(names)}',
                                bars=[(si, k, col, s['ncol'] - 1, t, on) for k, t in enumerate(names)]))
        return ' '
    heard = {}

    def has(notes):
        """what each voice has at the bars as they are now, with the notes written by hand so far or without them (a note is counted among those that were read)"""
        key = json.dumps([out.get(k) for k in ('systems', 'swaps')] + [out.get('notes') if notes else None], sort_keys=True)
        if key not in heard:
            heard[key] = note_edits.Heard(fused, voices, {k: out.get(k) for k in ('systems', 'swaps', 'order', *(['notes'] if notes else []))})
        return heard[key]

    def edit(m):
        """a note written by hand: added to a note of a voice, put in its place, taken away, or put in at a beat"""
        n = int(m.group('n') or m.group('n2')); si, s = system_of(n); name = note_edits.name
        if s is None:
            return ' '
        hand = note_edits.hand(m.group('voice')); v = hand or staff_name(m.group('voice')); col = no[si].index(n)
        now = standing(si, col)
        if hand:
            keys = keyboard(si, col)
            if len(keys) != 2:
                bad.append(f'bar {n}: right hand and left hand are the two staves of a keyboard, and {"no staff" if not keys else "one staff" if len(keys) == 1 else f"{len(keys)} staves"} '
                           f'of this system {"are" if len(keys) > 1 else "is"} read as a keyboard\'s (page {s["page"]}, system {s["system"] + 1})'); return ' '
            k = keys[note_edits.HANDS.index(hand)]; now[k] = [hand]
        else:
            k = next((k for k, vs in enumerate(now) if v in vs), None)
            k = next((k for k, vs in enumerate(now) if any(v.startswith(x) or x.startswith(v) for x in vs)), None) if k is None else k
        if k is None:
            bad.append(f'bar {n}: no staff holds {v} there'); return ' '
        if m.group('durs'):
            return all_lengths(m, n, si, s, col, k, v, now[k])
        word = ('len' if m.group('dur') else m.group('tie') or m.group('op') or m.group('op2') or m.group('op3')).lower(); L = F(s['lengths'][col])
        op = 'add' if word in ('add', '加', '加上') else 'set' if word in ('set', 'change', '改', '改成') else \
            'insert' if word in ('insert', '插入') else 'len' if word == 'len' else ('untie' if word[0] in 'u拿去刪' else 'tie') if m.group('tie') else 'drop'
        held = op in ('tie', 'untie', 'len')
        of, ps = note_edits.pitches(next((m.group(x) for x in ('of', 'of2', 'of3', 'of4', 'of5') if m.group(x)), None)), note_edits.pitches(m.group('pitches'))
        if op == 'drop' and ps:
            of, ps = ps, []
        if op != 'drop' and not held and not ps:
            bad.append(f'bar {n}: {word} needs the notes, as C4 (middle C), F#4, Bb3'); return ' '
        if len(of) > 1 or word == 'change' and not of:
            spot = f'bar {n} beat {m.group("beat")} {v}' if m.group('beat') else f'bar {n} note {m.group("nth") or m.group("nth2") or 1} {v}'
            bad.append(f'bar {n}: please name one note at a time' + offer(', as ', lambda: ['; '.join(f'{spot} drop {name(p)}' for p in of)] if op == 'drop' else [])); return ' '
        if m.group('beat'):
            on = F(m.group('beat')).limit_denominator(48) - 1
            if not 0 <= on < L:
                bad.append(f'bar {n} has {L} beats, there is no beat {m.group("beat")}'); return ' '
        else:
            on = None
        who = [x for x in now[k] if x == v] or [x for x in now[k] if v.startswith(x) or x.startswith(v)]          # B1 of a staff of T and B: B
        if len(now[k]) > 1 and len(who) > 1:
            bad.append(f'bar {n}: staff {k + 1} holds {" and ".join(who)}: please say which of them'); return ' '
        shared = len(now[k]) > 1; u = who[0] if shared else now[k][0]
        if on is None:
            nth = int(m.group('nth') or m.group('nth2') or 1)
            ons = sorted({w for w, _, _ in has(False).of(u, si, k, col)})
            if nth > len(ons):
                bad.append(f'bar {n}: {u} has {len(ons)} notes there, not {nth}'); return ' '
            on = ons[nth - 1]
        beat_ = lambda w: f'{float(w) + 1:g}'; spot = f'beat {m.group("beat")}' if m.group('beat') else f'note {nth}'          # as an answer names it
        slot = f'p{s["page"]}.s{s["system"]}.b{col}@{on}'; stored = (out.get('notes') or {}).get(slot) or []
        old_ones = [x for x in stored if shared and x['staff'] == k and not x.get('voice')]          # from before the voice was kept: they change them all
        if old_ones:        # what is said now takes their place, also in what the voices have there; put back where it is not taken
            out['notes'][slot] = [x for x in stored if x not in old_ones]
        refused = lambda why: (bad.append(why), old_ones and out['notes'].update({slot: stored})) and ' '
        here = lambda x: [(p, sure) for w, p, sure in has(True).of(x, si, k, col) if w == on]
        mine = here(u); others = {x: here(x) for x in now[k] if x != u}; at = f'bar {n}, beat {on + 1}'
        called = lambda p: name(p) if p else 'a note without pitch'
        there = [(p, [x for x in now[k] if p in [q for q, _ in here(x)]], all(sure for x in now[k] for q, sure in here(x) if q == p)) for p in {json.dumps(p): p for x in now[k] for p, _ in here(x)}.values()]
        listed = ', '.join(f'{called(p)} ({" and ".join(xs)}{"" if sure else ", not certain whose"})' for p, xs, sure in sorted(there, key=lambda z: -note_edits.midi(z[0]) if z[0] else 0)) or 'no note that begins there'
        read = f'The program reads there on staff {k + 1}: {listed}'
        if op != 'insert' and not mine:
            return refused(f'{at}: {u} has no note that begins there. {read}')
        old = None
        if of:
            hit = [p for p, _ in mine if p and list(p[:2]) == of[0][:2] and of[0][2] in (None, p[2])]
            if len(hit) > 1 and all(p == hit[0] for p in hit):       # one pitch, read twice: neither of the two can be named; the line that says the moment anew can
                new = [note_edits.nearest(p, hit[0]) if p[2] is None else p for p in ps]; rest = list({json.dumps(p): p for p, _ in mine if p and p != hit[0]}.values()); whole = [*(new if op == 'set' else [] if op == 'drop' else [hit[0]]), *rest]
                return refused(f'{at}: the program has {name(hit[0])} of {u} {len(hit)} times there, so it is not certain which one is meant. Say what {u} has there, each note once'
                               + offer(', as ', lambda: [f'bar {n} beat {beat_(on)} {u} ' + (f'set {" ".join(map(name, whole))}' if whole else 'drop')], '' if op in ('set', 'drop') else ', and give this line again behind it'))
            if len(hit) != 1:
                return refused(f'{at}: {u} has {"no" if not hit else "more than one"} {name(of[0])}. {read}. Name a note as it is read, with its octave as it sounds')
            old = list(hit[0])
        elif (held or hand and op == 'drop') and len(mine) > 1:
            return refused(f'{at}: {u} has {len(mine)} notes there. {read}. Say which one'
                           + offer(', as ', lambda: [f'bar {n} {spot} {u} ' + (f'{name(p)} len {m.group("dur")}' if op == 'len' else f'{op} {name(p)}') for p, _ in mine if p]))
        elif held and not mine[0][0]:
            return refused(f'{at}: the note of {u} there is without pitch, and its {"length" if op == "len" else "tie"} cannot be changed')
        elif held and not mine[0][1]:
            return refused(f'{at}: it is not certain that {called(mine[0][0])} is a note of {u}. {read}. Name the note' + offer(', as ', lambda: [f'bar {n} {spot} {u} set {called(mine[0][0])}'], ',') + ' if it is')
        elif held:
            old = list(mine[0][0])
        elif op in ('set', 'drop') and shared and not all(sure for _, sure in mine):
            return refused(f'{at}: it is not certain which of the notes {u} sings. {read}. Say which one' + offer(', as ', lambda: [f'bar {n} beat {beat_(on)} {u} ' + (f'change {name(q)} to {name(ps[0])}' if op == 'set' else f'drop {name(q)}') for q, _ in mine if q]))
        near = old or next((p for p, _ in mine if p), None)
        for i, p in enumerate(ps):
            if p[2] is None:
                ps[i] = note_edits.nearest(p, near) if near else None
                if ps[i] is None:
                    return refused(f'{at}: please write {name(p)} with its octave, as {name([*p[:2], 4])}')
        if old and ps == [old]:
            return refused(f'{at}: {u} has {name(old)} there already')
        e = dict(staff=k, op=op, pitches=ps, voice=u, **(dict(of=old) if old else {}))
        if op == 'insert':
            e['dur'] = str(min(note_edits.long(m.group('len') or '1'), L - on))
            if F(e['dur']) <= 0:
                return refused(f'{at}: {m.group("len")} is no length')
        extra = []; i = has(True).bar(si, col); was = has(True).ties(u, i, k); whole = lengths_of(si, s, col, k, u)
        if held:
            i, ev = has(True).bar(si, col), [x for x in has(True).track(u)[has(True).bar(si, col)] if x['staff'] == k and not x['grace'] and x.get('place', x['written']) == on and note_edits.midi(old) in dict(x['notes'])][0]
            p = note_edits.midi(old); tied = dict(ev['notes'])[p]; nxt = has(True).next(u, i, ev, p); met = [y for y, _ in nxt]
        if op == 'tie':
            if tied and any(met):
                return refused(f'{at}: {name(old)} of {u} is tied to the next note already')
            if not any(met):
                return refused(f'{at}: {name(old)} of {u} cannot be tied: a tie leads to the next note of the voice, of the same pitch, and where it ends ' + ('; '.join(dict.fromkeys(y for _, y in nxt)) or 'the bar is not played'))
            twice = has(True).twice(u, i, ev, p)
            if twice:
                b, w, qs = twice
                return refused(f'{at}: {name(old)} of {u} cannot be tied yet: the program has {name(old)} more than once where the tie ends (bar {b + 1}, beat {note_edits.quarters(w + 1)}), so it is not certain which one goes on. '
                               f'Say first what {u} has there, each note once' + offer(', as ', lambda: [f'bar {b + 1} beat {beat_(w)} {u} set {" ".join(map(name, qs))}'], ',') + ' and give the tie again behind it')
        elif op == 'untie' and not tied:
            return refused(f'{at}: {name(old)} of {u} has no tie to the note behind it. Name the note a tie begins at')
        elif op == 'len':
            if whole:
                return refused(f'{at}: the lengths of all notes {u} has in this bar were given by an answer. Say them all again, with the length you mean' + offer(', as ', lambda: other_lengths(si, s, col, k, u, n, L, on, note_edits.long(m.group('dur')))) + given_now(si, s, col, k, u, L))
            if F((out.get('lengths') or {}).get(f'p{s["page"]}.s{s["system"]}.b{col}') or L) != L:
                return refused(f'{at}: this answer gives the bar another length, and what is read in it can be another then. Say the length of the bar first, and that of the note in the next answer')
            new = note_edits.long(m.group('dur')); line = has(True).held(u, si, k, col); d = next(x[2] for x in line if x[0] == on and x[3] == p)
            behind = [x for x in line if x[0] > on and (not hand or x[3] == p)]
            if new <= 0 or new == d:
                return refused(f'{at}: {m.group("dur")} is no length' if new <= 0 else f'{at}: {name(old)} of {u} is {note_edits.quarters(d)} quarter notes long already')
            if on + new > L:
                return refused(f'{at}: a note of {note_edits.quarters(new)} quarter notes goes over the end of the bar, which is {note_edits.quarters(L)} long. A note that sounds into the next bar is written as two with a tie' + (': it is tied to the next one already' if tied and any(met) and L - on == d else '')
                               + offer(': ', lambda: ['; '.join([*([f'bar {n} beat {beat_(on)} {u} {name(old)} len {note_edits.quarters(L - on)}'] if L - on != d else []), f'bar {n} beat {beat_(on)} {u} tie {name(old)}']), f'bar {n} beat {beat_(on)} {u} {name(old)} len {note_edits.quarters(L - on)}'] if not (tied and any(met) and L - on == d) else [],
                                       other='' if tied and any(met) else f', and the next bar has to begin with {name(old)} for that'))
            if behind and on + new > behind[0][1]:
                x = behind[0]; q = next(q for w, q, _ in has(True).of(u, si, k, col) if w == x[0] and (q is None or note_edits.midi(q) == x[3]))
                return refused(f'{at}: a note of {note_edits.quarters(new)} quarter notes covers {called(q)} of {u} at beat {note_edits.quarters(x[1] + 1)}. Where the notes behind it move too, give the lengths of the whole bar in one line'
                               + (offer(', as ', lambda: other_lengths(si, s, col, k, u, n, L, on, new)) + given_now(si, s, col, k, u, L) if not hand or row_of(si, s, col, k, u, L)[0] else ''))
            e['dur'] = str(new); extra = [f'{u} is silent from beat {note_edits.quarters(on + new + 1)} to beat {note_edits.quarters(min([x[1] for x in line if x[1] >= on + d] + [L]) + 1)}'] if new < d and len(mine) == 1 and not hand else []
            over = [f'{called(next((q for w, q, _ in has(True).of(u, si, k, col) if w == x[0] and q and note_edits.midi(q) == x[3]), None))} (beat {note_edits.quarters(x[1] + 1)})' for x in line if on + d <= x[1] < on + new]
            extra += [f'it sounds on over {", ".join(over)} of the same hand'] if over else []           # only a hand can: of a voice, and at the same pitch, it is refused above
        if whole and (op == 'insert' or op == 'drop' and len(mine) == (1 if old else len(mine))):
            key = f'p{s["page"]}.s{s["system"]}.b{col}@0'; out['notes'][key] = [x for x in out['notes'][key] if x is not whole]; stored = [x for x in stored if x is not whole]
            extra.append(f'the lengths an earlier answer gave the notes of {u} in this bar ({" ".join(note_edits.quarters(F(x)) for x in whole["durs"])}) no longer fit and are taken back: say them again with all its notes and rests' + given_now(si, s, col, k, u, L))
        apart = has(True).apart(u, i, k, on)
        out.setdefault('notes', {}).setdefault(slot, []).append(e)
        if op in ('set', 'add', 'drop'):
            extra += note_edits.several_told(apart, has(True).apart(u, i, k, on))
        line = len(told)
        if op in ('tie', 'untie'):
            mark = tied_now.by_hand(u, (i, k, on, p))
        if op != 'tie':
            mid = lambda qs: [note_edits.midi(q) for q in qs if q]
            tied_now.step(line, u, i, k, was, has(True).ties(u, i, k), on, mid([old] if old else [p for p, _ in mine]) if op in ('set', 'drop') else (), mid(ps))
        one = old or (mine[0][0] if len(mine) == 1 else None)

        def too(x, ns):         # the voice x has the same note: the line that does the same to it
            if op not in ('set', 'drop') or not one or [sure for p, sure in ns if p and list(p) == list(one)] != [True]:
                return ''
            do = f'set {" ".join(map(name, ps))}' if op == 'set' else 'drop'
            if len(ns) > 1:
                do = f'drop {name(one)}' if op == 'drop' else f'change {name(one)} to {name(ps[0])}' if len(ps) == 1 else ''
            return offer(' (to change it for {} too, say '.format(x), lambda: [f'bar {n} beat {beat_(on)} {x} {do}'], ')') if do else ''
        names = ' '.join(map(name, ps)); was_ = name(old) if old else ' '.join(called(p) for p, _ in mine)
        told.append(f'bar {n}, staff {k + 1} ({"+".join(now[k])}), beat {on + 1}: ' + dict(
            add=f'{names} is added to {was_} of {u}', set=f'{was_} of {u} becomes {names}', drop=f'{was_} of {u} is taken away',
            insert=f'{names} is put in for {u}, {e.get("dur")} quarter notes long', tie=later(lambda: f'{was_} of {u} is tied; it goes on in the next note{note_edits.but_not(nx)}' if (nx := tied_now.next(mark, has(True))) else
                      f'{was_} of {u} is not tied in the end: another line of this answer takes away the note it leads to, or the tie'),
            untie=later(lambda: f'the tie from {was_} of {u} is taken away' + (', and given again by another line of this answer' if tied_now.next(mark, has(True)) else ': the note ends where it is written')),
            len=f'{was_} of {u} is {note_edits.quarters(F(e.get("dur") or 0))} quarter notes long (it was {note_edits.quarters(d) if op == "len" else ""})')[op]
            + ''.join(f'; {x} keeps {" ".join(called(p) for p, _ in ns)}{too(x, ns)}' for x, ns in others.items() if ns) + ''.join(f'; {x}' for x in extra) + later(lambda: ''.join(f'; {x}' for x in tied_now.told(line, has(True))))
                    + ('. What an earlier answer changed there for ' + ' and '.join(now[k]) + ' together no longer holds' if old_ones else ''))
        return ' '
    def lengths_of(si, s, col, k, u):
        """the answer that gives the lengths of all notes of a voice in a bar, or None"""
        return next((x for x in (out.get('notes') or {}).get(f'p{s["page"]}.s{s["system"]}.b{col}@0') or [] if x['op'] == 'lengths' and x['staff'] == k and x.get('voice') == u), None)

    def row_of(si, s, col, k, u, L):
        """the notes and rests of a voice in a bar one after another: ([(where it was read, how long, in words)], None), or (None, why it is no such row)"""
        line = has(True).held(u, si, k, col); begins = sorted({x[1] for x in line}); spell = [(w, q) for w, q, _ in has(True).of(u, si, k, col)]; row, t = [], F(0)
        rests = sorted({F(e['onset']) for e in BAR.adopted(s['staves'][k]['bars'][col]) or [] if e['rest']})

        def silent(a, b):
            cuts = [a, *(r for r in rests if a < r < b), b]; row.extend((x, y - x, 'rest') for x, y in zip(cuts, cuts[1:]) if y > x)
        for j, at in enumerate(begins):
            here = [x for x in line if x[1] == at]; end = begins[j + 1] if j + 1 < len(begins) else L
            if len({x[2] for x in here}) > 1 or at + here[0][2] > end:
                return None, f'{u} has notes there that sound while another one begins or ends (beat {note_edits.quarters(at + 1)}), so its lengths are no single row: give the length of one note at a time' + one_length(si, col, k, u)
            silent(t, at); row.append((here[0][0], here[0][2], ' '.join(dict.fromkeys(note_edits.name(q) if q else 'a note without pitch' for w, q in spell if w == here[0][0])))); t = at + here[0][2]
        silent(t, L)
        return row, None

    def one_length(si, col, k, u, given=None, nth=None):
        """how to say the length of one note of a voice in a bar, with a note that is there. given: the length the user wrote, nth: of which note"""
        def lines():
            line = has(True).held(u, si, k, col); name = {(w, note_edits.midi(q)): note_edits.name(q) for w, q, _ in has(True).of(u, si, k, col) if q}; ons = sorted({w for w, _, _ in has(False).of(u, si, k, col)})
            for w, _, d, p in sorted(line, key=lambda x: nth is not None and x[0] in ons and ons.index(x[0]) != nth - 1)[:4]:
                if (w, p) in name:
                    yield from (f'bar {no[si][col]} beat {float(w) + 1:g} {u} {name[w, p]} len {note_edits.quarters(x)}' for x in (given, d / 2) if x)
        return offer(', as ', lines)

    def other_lengths(si, s, col, k, u, n, L, on, new):
        """the line that gives a voice the lengths it has in a bar, one of them another: what it is longer or shorter by is taken from the rest behind it, or given to it"""
        row = row_of(si, s, col, k, u, L)[0] or []; at = next((j for j, x in enumerate(row) if x[0] == on and x[2] != 'rest'), None)
        if at is None or at + 1 >= len(row) or row[at + 1][2] != 'rest' or row[at + 1][1] + row[at][1] <= new:
            return []
        ds = [x[1] for x in row]; ds[at + 1] += ds[at] - new; ds[at] = new
        return [f'bar {n} {u} lengths {" ".join(map(note_edits.quarters, ds))}']

    def given_now(si, s, col, k, u, L):
        """the notes and rests a voice has in a bar when all of the answer is done, for the user to give their lengths"""
        def say():
            row = row_of(si, s, col, k, u, L)[0]
            return f'. They are {len(row)} now, in quarter notes: ' + ', '.join(f'{note_edits.quarters(d)} ({x})' for _, d, x in row) if row else ''
        return '' if trying else later(say)

    def all_lengths(m, n, si, s, col, k, v, here):
        """how long every note and rest is that a voice has in a bar"""
        q = note_edits.quarters; L = F(s['lengths'][col]); who = [x for x in here if x == v] or [x for x in here if v.startswith(x) or x.startswith(v)]
        if len(here) > 1 and len(who) > 1:
            bad.append(f'bar {n}: staff {k + 1} holds {" and ".join(who)}: please say which of them'); return ' '
        u = who[0] if len(here) > 1 else here[0]; new = [note_edits.long(x) for x in re.findall(note_edits.LONG, m.group('durs'))]
        if m.group('nth') or m.group('nth2') or m.group('beat'):
            bad.append(f'bar {n}: lengths gives those of all notes and rests {u} has in the bar, so no note is named' + offer(': ', lambda: [f'bar {n} {u} lengths {" ".join(map(note_edits.quarters, new))}'])
                       + '. The length of one note is said with len' + one_length(si, col, k, u, *((new[0], int(m.group('nth') or m.group('nth2'))) if m.group('nth') or m.group('nth2') else ()))); return ' '
        if F((out.get('lengths') or {}).get(f'p{s["page"]}.s{s["system"]}.b{col}') or L) != L:
            bad.append(f'bar {n}: this answer gives the bar another length, and what is read in it can be another then. Say the length of the bar first, and those of the notes in the next answer'); return ' '
        slot = f'p{s["page"]}.s{s["system"]}.b{col}@0'; earlier = lengths_of(si, s, col, k, u); stored = (out.get('notes') or {}).get(slot) or []
        before, was = row_of(si, s, col, k, u, L)[0], has(True).ties(u, has(True).bar(si, col), k)
        if earlier:             # what is said now takes its place
            out['notes'][slot] = [x for x in stored if x is not earlier]

        def refused(why):
            if earlier:
                out['notes'][slot] = stored
            bad.append(f'bar {n}: {why}'); return ' '
        row, why = row_of(si, s, col, k, u, L); listed = lambda r: ', '.join(f'{q(d)} ({x})' for _, d, x in r)
        if why:
            return refused(why)
        if not any(x != 'rest' for *_, x in row):
            return refused(f'{u} has no note there')
        if len(new) != len(row) or sum(new) != L or min(new) <= 0:
            return refused(f'{len(new)} lengths are given, {q(sum(new))} quarter notes in all; {u} has {len(row)} notes and rests there, and the bar is {q(L)} long. The program reads, in quarter notes: {listed(row)}')
        if new == [d for _, d, _ in before or row]:
            return refused(f'{u} has these lengths there already: {listed(before or row)}')
        out.setdefault('notes', {}).setdefault(slot, []).append(dict(staff=k, op='lengths', voice=u, durs=[str(x) for x in new], **{'from': [str(x) for x, _, _ in row]}))
        i = has(True).bar(si, col); line = len(told); tied_now.step(line, u, i, k, was, has(True).ties(u, i, k))
        told.append(f'bar {n}, staff {k + 1}: the lengths of {u}, in quarter notes: {listed(before or row)} -> {listed([(x, d, w) for (x, _, w), d in zip(row, new)])}' + later(lambda: ''.join(f'; {x}' for x in tied_now.told(line, has(True)))))
        return ' '
    # a name of several words (Tenor Solo), or with a mark (S'), is read whole where this piece has it
    many = sorted({x for v in voices['systems'] for r in v['staves'] for y in [r, *(r.get('changes') or [])] for x in y.get('voices') or [] if not re.fullmatch(r'[\w\-]+', x)}, key=len, reverse=True)
    voice_ = '|'.join([re.escape(x) + r'(?!\w)' for x in many] + [r'[A-Za-z][\w\-]*'])
    at_ = r'(?:\s*(?:,?\s*notes?\s*(?P<nth>\d+)|第\s*(?P<nth2>\d+)\s*個?音符?|,?\s*beat\s*(?P<beat>\d+(?:\.\d+)?)))?'
    one = note_edits.PITCH
    said = re.sub(bar_ + at_ + r'\s*(?P<voice>' + note_edits.HAND + '|' + voice_ + r')\s*(?:(?P<op2>change)\s+(?P<of>' + one + r')\s*(?:to|->|→)|把\s*(?P<of2>' + one + r')\s*(?P<op>改成?|刪[掉除]?)'
                  r'|(?:的?\s*(?P<of3>' + one + r'))?\s*(?P<tie>untie|tie|[接加]上?連結線|[拿去刪]掉連結線)(?:\s*(?P<of4>' + one + r'))?'
                  r'|(?:的?\s*(?P<of5>' + one + r'))?\s*(?:len(?:gth)?(?![A-Za-z])|長度)\s*(?:is\b|=|是|改[成為])?\s*(?P<dur>' + note_edits.LONG + ')'
                  r'|(?:lengths|各音長度)\s*[:：]?\s*(?P<durs>' + note_edits.LONG + r'(?:[\s,，、]*' + note_edits.LONG + ')*)'
                  r'|(?P<op3>add|insert|set|drop|remove|加上?|插入|改成?|刪[掉除]?))'
                  r'[\s:：]*(?P<pitches>' + one + r'(?:[\s,+]*' + one + r')*)?(?:\s*(?:len|長度)\s*(?P<len>' + note_edits.LONG + '))?', edit, said)
    rest = re.sub(bar_ + nth_ + r'\s*(?:[:：=]|->|→)\s*(?P<names>[^\n;；。]+?)(?:\.(?=\s|$)|(?=[\n;；。]|$))', lambda m: take(_Both(m)), said)
    # the crossings after the changes: they speak of the staves as the changes leave them
    rest = re.sub(bar_ + nth_ + r'\s*(?:swap|cross|交叉|對調|交換)\s*(?P<voice>' + voice_ + ')', swap, rest)
    rest = re.sub(bar_ + nth_ + r'\s*(?P<voice>' + voice_ + r')\s*(?:交叉|對調|交換)', swap, rest)
    return (told, bad, rest) if trying else (later.written(told), later.written(bad), rest)


NAME = re.compile(r'[A-Z]|piano$|instrument|skip$')         # a name of a voice begins with a capital letter: "is wrong" names none
OF_BARS = re.compile(r'(?i)小節|\b(?:bars?|measures?|mm?\.)\s*\d')
_STAFF = [re.compile(r'(?i)(?<![A-Za-z])p(?:age)?\.?\s*(?P<page>\d+)[\s,，]*s(?:ystem)?\.?\s*(?P<system>\d+)[\s,，]*staff\s*(?P<staff>\d+)\s*(?:is|[:：=]|->|→)\s*(?P<name>[^\n,，;；。]+?)(?:\.(?=\s|$)|(?=[\n,，;；。]|$))'),
          re.compile(r'第?\s*(?P<page>\d+)\s*頁[\s,，的]*第?\s*(?P<system>\d+)\s*個?系統[\s,，的]*第?\s*(?P<staff>\d+)\s*行(?:譜表?)?\s*(?:是|唱|[:：=])\s*(?P<name>[^\n,，;；。]+?)(?=[\n,，;；。]|$)')]


def name_staff(out, slot, k, name, n):
    """one staff (k, from 0) of a system of n staves, named in answers.json"""
    here = out.setdefault('systems', {}).setdefault(slot, {}); here.pop('every', None)
    row = here.get('staves') or [None] * n
    here['staves'] = row[:k] + [name] + row[k + 1:]
    if k in here.get('blank', ()):
        here['blank'] = [x for x in here['blank'] if x != k]


def one_staff(said, fused, out):
    """who is on one staff of one system, written out:
        page 8 system 2 staff 3 is T        (第 8 頁第 2 系統第 3 行是 T)
    systems and staves are counted from 1, down the page and down the system. The other staves stay as they are.
    -> ([what was understood], [what could not be placed], the answer without them)"""
    told, bad = [], []

    def take(m):
        page, system, staff = (int(m.group(k)) for k in ('page', 'system', 'staff')); name = without_article(m.group('name'))
        if name == '':
            return m.group(0)
        if name is None:
            of = m.group('name').strip().split(None, 1)[1]; bad.append(f'page {page} system {system} staff {staff}: "{m.group("name").strip()}" can be {of} alone, or A and {of} on one staff. Please write "{staff_name(of)}" or "A+{staff_name(of)}"'); return ' '
        name = staff_name(name)
        if not NAME.match(name):                # in other words (男高音): left to the model, which writes the name in the short form
            return m.group(0)
        slot, why = playing_order.named(f'page {page} system {system} bar 1', fused['systems'], ())
        si, s = next(((i, s) for i, s in enumerate(fused['systems']) if slot and places.slot(s) == slot.rpartition('.b')[0]), (None, None))
        if s is None or not 1 <= staff <= len(s['staves']):
            bad.append(why or f'system {system} of page {page} has {len(s["staves"])} staves, not {staff}'); return ' '
        name_staff(out, places.slot(s), staff - 1, name, len(s['staves']))
        told.append(places.Told(f'page {page} system {system} staff {staff} -> {name}', staff=(si, staff - 1, name))); return ' '
    for pat in _STAFF:
        said = pat.sub(take, said)
    return told, bad, said


_OCTAVE = [re.compile(r'(?i)p(?:ages?)?\.?\s*(?P<page>\d+)\s*,?\s*s(?:ystems?)?\.?\s*(?P<system>\d+)\s*,?\s*staff\s*(?P<staff>\d+)\s*sounds?\s*(?:(?P<low>(?:an|one)\s+octave\s+lower)|as\s+written)'),
           re.compile(r'第\s*(?P<page>\d+)\s*頁\s*第?\s*(?P<system>\d+)\s*(?:個)?系統\s*第?\s*(?P<staff>\d+)\s*行\s*(?:要|應該)?(?:(?P<low>低(?:一個)?八度)|照寫的音高)')]


def octaves(said, fused, out):
    """the octave a staff on a treble clef sounds in, written out:
        page 8 system 2 staff 3 sounds an octave lower        (第 8 頁第 2 系統第 3 行低八度), or: sounds as written
    kept in answers.json "octaves"; fuse.py goes by it. -> ([what was understood], [what could not be done], the answer without them)"""
    told, bad = [], []

    def take(m):
        page, system, staff = (int(m.group(k)) for k in ('page', 'system', 'staff')); here = [s for s in fused['systems'] if s['page'] == page]
        s = here[system - 1] if 1 <= system <= len(here) else None; at = f'page {page} system {system} staff {staff}'
        if s is None or not 1 <= staff <= len(s['staves']):
            bad.append(f'{at}: there is no such staff'); return ' '
        if (s['staves'][staff - 1].get('clef') or [''])[0] != 'G':
            bad.append(f'{at} has no treble clef as read here: its octave cannot be set'); return ' '
        out.setdefault('octaves', {}).setdefault(places.slot(s), {})[str(staff - 1)] = -1 if m.group('low') else 0
        told.append(places.Told(f'{at} sounds {"an octave lower than written" if m.group("low") else "as written"}', octave=next(i for i, x in enumerate(fused['systems']) if x is s))); return ' '
    for pat in _OCTAVE:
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


def of_some(r):
    """is a correction of a layout about certain systems of it, and not about every one?"""
    return bool(r.get('pages') or r.get('systems'))


def parts_hold(told, fused, voices, out):
    """the lines about some bars of a staff or a system, each told as the answer leaves those bars: where something else holds there, that is said, and what"""
    rows = was_is.rows_of(fused['systems'], voices, out); new = []; about = [x for x in told if getattr(x, 'bars', None)]
    for x in places.with_places(told):
        if not getattr(x, 'bars', None):
            new.append(x); continue
        there = lambda si, k, c: questions.now_named(questions.role_at(rows[si][k], c, fused['systems'][si]['lengths'][c]))
        ok = all(there(si, k, c) == questions.now_named(questions.role_of(n)) for si, k, a, b, n, _ in x.bars for c in range(a, b + 1))
        over = ' and '.join(f'"{y}"' for y in about if y is not x and overlap(x, y) == 'around')
        new.append(x if ok else x + f': only in part, {over + ", which is about less," if over else "what was said before"} holds over it (see below what changes)')
    return new


def overlap(x, y):
    """how two lines about some bars stand to each other: None where they share no bar of a staff or say the same of all they share, 'inside' where x lies
    wholly inside y, which says more, 'around' the other way round, else 'odds': neither is the more exact, and the user is to say which holds"""
    span = lambda b: ((b[2], b[5]), (b[3] + 1, 0)); same = lambda a, b: questions.role_of(a[4]) == questions.role_of(b[4])
    shared = [(a, b) for a in x.bars for b in y.bars if a[:2] == b[:2] and max(span(a)[0], span(b)[0]) < min(span(a)[1], span(b)[1])]
    if all(same(a, b) for a, b in shared):
        return None
    within = lambda p, q: all(any(a[:2] == b[:2] and span(b)[0] <= span(a)[0] and span(a)[1] <= span(b)[1] for b in q.bars) for a in p.bars)
    i, o = within(x, y), within(y, x)
    return 'odds' if i == o else 'inside' if i else 'around'


def lay_bars(told, base, fused, out):
    """the lines of one answer about some bars, laid down again from what stood there before it (base) where two of them meet and differ: the wider first,
    whichever was written first, and of two of which neither is the more exact neither -> [the pairs of these]"""
    lines = [x for x in told if getattr(x, 'bars', None)]; pairs = [(x, y, overlap(x, y)) for i, y in enumerate(lines) for x in lines[:i]]
    if not any(how in ('inside', 'odds') for _, _, how in pairs):       # each more exact line was written behind the wider one, and lies on it
        return []
    odd = [(x, y) for x, y, how in pairs if how == 'odds']; void = [x for pair in odd for x in pair]; now = out.setdefault('systems', {})
    for slot in dict.fromkeys(places.slot(fused['systems'][b[0]]) for x in lines for b in x.bars):
        here = now.setdefault(slot, {}); here.pop('changes', None); was = base.get(slot) or {}
        here.update({k: copy.deepcopy(was[k]) for k in ('changes', 'every') if k in was and k not in here})
    for x in sorted((x for x in lines if not any(x is v for v in void)), key=lambda x: -sum(b[3] + 1 - b[2] - F(b[5]) / 1000 for b in x.bars)):
        for si, k, a, b, name, on in x.bars:
            s = fused['systems'][si]; here = now.setdefault(places.slot(s), {}); here.pop('every', None)
            new = {'staff': k, 'from': f'b{a}' + (f'@{on}' if on else ''), 'to': f'b{b}', 'voices': name}
            here['changes'] = names_over.laid_over(here.get('changes') or [], new, s['ncol']) + [new]
    for slot in [slot for slot, here in now.items() if not here]:
        del now[slot]
    if not now:
        del out['systems']
    return odd


def lines_of(renames, told, fused, voices):
    """what one answer says of the staves, line by line: [dict(text, hit: the systems it is about, names: {staff: name}, level, r: the
    correction of a layout | None, at: its place in told)], in the order in which they are laid down, whichever was written first: of every
    system of a layout, of certain systems of it (the more of them the earlier), of one staff. told: what was understood, with the lines about one staff"""
    at = [f'page {s["page"]} system {n}' for s, n in zip(fused['systems'], questions.numbers_down(fused['systems']))]; out = []
    for r in renames:
        text = f'{r["layout"].strip()}{" p" + r["pages"].strip() if r.get("pages") else ""}{" s" + r["systems"].strip() if r.get("systems") else ""}: {", ".join(n or "?" for n in r["names"])}'
        out.append(dict(text=f'"{text}"', hit=systems_meant(r, voices), names={k: staff_name(n) for k, n in enumerate(r['names']) if n and k not in r.get('unnamed', ())}, level=1 if of_some(r) else 0, r=r))
    for i, x in enumerate(places.with_places(told)):
        if getattr(x, 'staff', None):
            si, k, name = x.staff; out.append(dict(text=f'"{at[si]} staff {k + 1}: {name}"', hit=[si], names={k: name}, level=2, r=None, at=i))
    return sorted(out, key=lambda x: (x['level'], -len(x['hit'])))


def at_odds(lines):
    """the pairs of lines of one answer that name a staff differently and of which neither is the more exact: the user is to say which holds"""
    return [(x, y) for i, y in enumerate(lines) for x in lines[:i] if x['level'] == y['level'] and set(x['hit']) & set(y['hit']) and not set(y['hit']) < set(x['hit'])
            and any(y['names'].get(k, n) != n for k, n in x['names'].items())]


def lay_down(lines, base, fused, voices, out):
    """the staves in answers.json as these lines leave them, one after the other, on what stood there before the answer (base) -> what each staff
    was named by: {(system, staff): [lines]}, the last of which holds"""
    by = {}; named = set(); now = out.setdefault('systems', {})
    for slot in dict.fromkeys(places.slot(fused['systems'][si]) for x in lines for si in x['hit']):
        here = {k: v for k, v in (now.get(slot) or {}).items() if k not in ('staves', 'every', 'blank')}; here.update({k: copy.deepcopy(v) for k, v in (base.get(slot) or {}).items() if k in ('staves', 'every', 'blank')})
        now[slot] = here
        if not here:
            del now[slot]
    for x in lines:
        if x.get('void'):
            continue
        if x['r']:
            place_rename(x['r'], voices, out, named)
        else:
            si = x['hit'][0]; (k, name), = x['names'].items(); name_staff(out, places.slot(fused['systems'][si]), k, name, len(fused['systems'][si]['staves']))
        for si in x['hit']:
            for k in x['names']:
                by.setdefault((si, k), []).append(x)
    if not now:
        del out['systems']
    return by


def staves_there(told, fused, rows, answers):
    """for every system of which this answer names a staff by its number: how many staves the program has there and who each of them is with the answer.
    The user counts on the page, and a staff the program left out or added makes the number another one. told: the lines understood"""
    hit = sorted({si for x in told for si in [*([x.staff[0]] if getattr(x, 'staff', None) else []), *([x.octave] if getattr(x, 'octave', None) is not None else []), *(b[0] for b in getattr(x, 'bars', None) or ())]}); out = []
    for si in hit:
        s = fused['systems'][si]; low = (answers.get('octaves') or {}).get(places.slot(s)) or {}; n = questions.numbers_down(fused['systems'])[si]
        other = [[x for x in dict.fromkeys(map(questions.now_named, r.get('changes') or ())) if x != questions.now_named(r)] for r in rows[si]]
        who = [questions.now_named(r) + (f' (in some bars {", ".join(o)})' if o else '')
               + {-1: ', an octave lower than written', 0: ', as written'}.get(low.get(str(k)), '') for k, (r, o) in enumerate(zip(rows[si], other))]
        out.append(f'page {s["page"]} system {n} has {places.staves(len(who))} as the program reads it, from the top: ' + '; '.join(f'staff {k} is {w}' for k, w in enumerate(who, 1)))
    return out


def said_back(lines, by, voices, out):
    """what each line about a layout or a system came to, told from the answers as they stand and not from what the line says: a line is told for the
    systems no other line is about; the others are told by themselves, each staff with the line it is named by"""
    vs = voices['systems']; at = [f'page {v["page"]} system {n}' for v, n in zip(vs, questions.numbers_down(vs))]; told = []; ids = questions.layout_ids(voices)[0]
    lines = [x for x in lines if not x.get('void')]; about = collections.Counter(si for x in lines if x['names'] for si in x['hit'])
    used = lambda x, si: [k for k in x['names'] if by[si, k][-1] is x]; short = lambda ks: f'sta{"ff" if len(ks) == 1 else "ves"} {", ".join(str(k + 1) for k in ks)}'

    def staff(si, k):
        given = (out.get('systems') or {}).get(places.slot(vs[si])) or {}; was = questions.now_named(vs[si]['staves'][k])
        return was, (given.get('staves') or {k: None})[k] or was, k in given.get('blank', ())
    say = lambda was, now, blank: f'not named in the answer, it stays as it was taken: {now}' if blank else f'{was} -> {now}' if now != was else f'{now}, as before'
    for x in (x for x in lines if x['r']):
        lay = x['r']['layout'].strip(); key, lay = next((k, i) for k, i in ids.items() if lay in (i, k)); rows = range(len(questions.layout_staves(key))); alone = [si for si in x['hit'] if about[si] < 2]; others = [si for si in x['hit'] if about[si] > 1]
        if not any(x['r']['names']):
            told.append(f'layout {lay} "{key}": no staff is named in ' + ('the answer, all stay as they were taken: ' + ' | '.join(questions.now_named(s) for s in vs[x['hit'][0]]['staves']) if len(lines) == 1 else 'this line, it changes nothing'))
        elif alone or not x['names']:
            cells = []
            for k in rows:
                cells.append(collections.OrderedDict())
                for si in alone or x['hit']:
                    cells[-1].setdefault(staff(si, k), []).append(at[si])
            scope = ', '.join(at[si] for si in alone or x['hit']) if of_some(x['r']) else f'every system: {len(alone)}' if not others else f'{len(alone)} of its {len(x["hit"])} systems'
            told.append(f'layout {lay} "{key}" ({scope}{"; EXCEPT " + ", ".join(at[si] for si in others) + ", see below" if others and alone else ""}) -> {" | ".join(" / ".join(dict.fromkeys(n for _, n, _ in c)) for c in cells)}'
                        + ''.join(f'\n    staff {k + 1}{" (" + ", ".join(on) + ")" if len(c) > 1 else ""}: {say(*what)}' for k, c in enumerate(cells) for what, on in c.items()))
        elif any(used(x, si) for si in x['hit']):
            parts = [(si, [k for k in x['names'] if k not in used(x, si)]) for si in x['hit'] if used(x, si)]; none = [si for si in x['hit'] if not used(x, si)]
            told.append(f'{x["text"]} is used for ' + ', '.join(at[si] + (f' EXCEPT {short(ks)}' if ks else '') for si, ks in parts) + (f', and NOT for {", ".join(at[si] for si in none)}' if none else '')
                        + '; other lines of this answer are about the same systems, see below')
        else:
            told.append(f'{x["text"]} is NOT USED, because every staff it names is named by ' + ' and '.join(dict.fromkeys(by[si, k][-1]['text'] for si in x['hit'] for k in x['names'])))
    for x in (x for x in lines if x['r'] and x['names'] and x['r'].get('pages')):          # a page has systems of other layouts too: named, not passed over in silence
        pages, nums = numbers(x['r']['pages']), numbers(x['r'].get('systems')); down = questions.numbers_down(vs)
        other = [f'{at[si]} ({ids[questions.layout_key(v["staves"])]})' for si, v in enumerate(vs) if si not in x['hit'] and v['page'] in pages and (nums is None or down[si] in nums)]
        if other:
            told.append(f'{x["text"]} says nothing of the systems of another layout on the pages it names: {", ".join(other)}')
    for si in [si for si in range(len(vs)) if about[si] > 1 and any(x['r'] and x['names'] and si in x['hit'] for x in lines)]:
        rows = [(k, staff(si, k), by.get((si, k), [])) for k in range(len(vs[si]['staves']))]
        told.append(f'{at[si]}, with all lines about it -> {" | ".join(s[1] for _, s, _ in rows)}'
                    + ''.join(f'\n    staff {k + 1}: {say(*s)}' + (f', by {ls[-1]["text"]}' + (f', which holds over {" and ".join(dict.fromkeys(x["text"] for x in ls[:-1]))}' if ls[1:] else '') if ls else '') for k, s, ls in rows))
    return told


def place_rename(r, voices, out, named=None):
    """one correction of what the staves of a layout are -> answers.json "systems", system by system. Said of every system the
    program read alike, it is kept with that reading ("every"): questions.py asks about one that turns up later.
    named: {(system, staff)} named so far in the same answer: such a staff is not open where this line leaves it open.
    -> (True, None) or (None, why it could not be placed)"""
    ids, where = questions.layout_ids(voices); named = set() if named is None else named
    key = next((k for k, i in ids.items() if i == r['layout'].strip() or k == r['layout'].strip()), None)
    if key is None:
        return None, f'no layout "{r["layout"]}"'
    if r.get('either'):
        w = r['either']
        return None, (f'"{" ".join(w)}" can be the name of one staff, or of {len(w)}, and layout {ids[key]} has {len(w)} staves. For {len(w)} staves put commas between them: '
                      f'"{ids[key]}: {", ".join(w)}"; for one, say which: "{ids[key]}: 1={" ".join(w)}"')
    names = [n and staff_name(n) for n in r['names']]
    if len(names) != len(questions.layout_staves(key)):
        return None, (f'layout {ids[key]} "{key}" has {len(questions.layout_staves(key))} staves, the answer names {len(names)} '
                      f'({", ".join(n or "?" for n in names)}): say what each staff is, top to bottom, two voices on one staff as "S+A"')
    there = [v['page'] for v in voices['systems']]; empty = sorted(p for p in numbers(r.get('pages')) or () if not min(there) <= p <= max(there))
    if empty:
        return None, f'this piece has no page{"s" if empty[1:] else ""} {", ".join(map(str, empty))}, so "{ids[key]} p{r["pages"].strip()}" is not used at all: please name only its pages, {min(there)} to {max(there)}'
    hit = systems_meant(r, voices)
    if not hit:
        return None, f'no system with layout {ids[key]} "{key}" on page(s) {r.get("pages") or "any"}, system(s) {r.get("systems") or "any"}'
    if not any(names):
        return True, None
    vs = voices['systems']
    reads = lambda v: v.get('layout_read')
    whole = {reads(vs[si]) for si in hit if not of_some(r) and all(sj in hit for sj, v in enumerate(vs) if reads(v) == reads(vs[si]))}
    for si in hit:
        here = out.setdefault('systems', {}).setdefault(places.slot(vs[si]), {}); here.pop('every', None)
        here.pop('blank', None); old = here.get('staves') or [None] * len(names)
        repeated = [k for k in r.get('unnamed', ()) if (si, k) in named]           # the model wrote the name the staff had, and another line names it
        blank = [k for k, n in enumerate(names) if (n is None or k in r.get('unnamed', ())) and (si, k) not in named]
        here.update(staves=[o if n is None or k in repeated else n for k, (n, o) in enumerate(zip(names, old))],
                    **(dict(every=reads(vs[si])) if reads(vs[si]) in whole and reads(vs[si]) else {}), **(dict(blank=blank) if blank else {}))
        named |= {(si, k) for k, n in enumerate(names) if n and k not in r.get('unnamed', ())}
    return True, None


def nothing_of(ans, options, bars=False):
    """has the model made nothing at all of an answer, neither a setting nor a yes nor a part it did not understand? (That a voice
    is sung is nothing where the user speaks of certain bars: what was said of them is lost)"""
    return not (ans['confirmed'] or ans['unclear'] or ans['renames'] or any(x.get('sound') for x in ans.get('percussion') or []) or any((ans.get('settings') or {}).values())
                or set(ans['reading_options']) - set(options) or set(options) - set(ans['reading_options'])
                or any(v['kind'] not in (('not mentioned', 'sung') if bars else ('not mentioned',)) or v.get('group') or v.get('timbre') or v.get('bars') and not bars for v in ans['voices']))


def filled_in(said, page):
    """what the user wrote into questions.md, where the answer is that whole page: the lines that are not printed on it. Every printed line is
    taken away once, and only where it is printed, under Answer or elsewhere: a line offered above and copied, or moved, by the user to where the
    answer goes stays. page: the text of questions.md -> the lines, or None where the answer is not the page"""
    def bare(x):            # without the marks of the format and of a quotation, and with the quotation marks a telephone changes or adds
        x = x.translate(str.maketrans('“”„‘’', '"""\'\'')); x = ' '.join(re.sub(r'^[\s>]*(?:[-*•]\s+|#+\s+)?', '', x).replace('`', '').split())
        return x[1:-1].strip() if len(x) > 2 and x[0] + x[-1] in ('""', "\'\'", '「」') and x[0] not in x[1:-1] else x
    said = [x for x in map(bare, said.splitlines()) if x]
    if questions.TITLE not in said:
        return None
    heads = {bare(x) for x in page.splitlines() if x.startswith('#')}

    def placed(lines):      # -> [(whether it stands under Answer, the line)]
        under, out = False, []
        for x in lines:
            under = x == 'Answer' if x in heads else under; out.append((under, x))
        return out
    # a line told apart on the page (questions.told_apart) stands in one piece where the page was copied as it is shown: both are taken as printed
    whole = []
    for x in page.splitlines():
        if whole and whole[-1] and x and not re.match(r'[-#`!]', x) and not re.match(r'[#`!]', whole[-1]):
            whole[-1] += ' ' + x
        else:
            whole.append(x)
    printed = collections.Counter(placed([bare(x) for x in page.splitlines()]))
    printed |= collections.Counter(placed(map(bare, whole)))
    own = []
    for under, x in placed(said):
        if printed[under, x] > 0:
            printed[under, x] -= 1
        else:           # without the sign for what is to be filled in, where it was written beside it
            own.append(re.sub(r'^\?\s+(?=\S)|(?<=\S)\s+\?$', '', x))
    return own


def named_now(voices, rows, answers):
    """the voices as they are after the answer, in their order: {name: whether the user has named a staff so}"""
    told = {n for s in (answers.get('systems') or {}).values() for x in [*(s.get('staves') or []), *(c['voices'] for c in s.get('changes') or [])] if x for n in questions.role_of(x)['voices']}
    on = {n for row in rows for x in row for y in [x, *(x.get('changes') or [])] for n in y.get('voices') or []}
    return {n: n in told for n in dict.fromkeys([*voices['voices'], *(n for row in rows for x in row for n in x['voices']), *sorted(on)]) if n in on}


def put_together(job, work, ahead, how, given):
    """the piece fused again with the answers as they are now stored -> its fused.json as BAR.rules gives it. given: what of the answer asks for it, in
    words; ahead, how: see done_now"""
    import contextlib, io, tempfile
    import fuse
    print(f'The piece is put together again with {given} you gave; for a long score this can take some minutes ...', flush=True)
    was = sys.argv
    with tempfile.TemporaryDirectory(dir=work) as d:
        try:
            sys.argv = [fuse.__file__, job, '--ahead', d, *how]
            with contextlib.redirect_stdout(io.StringIO()) as said:
                fuse.main()
        finally:
            sys.argv = was
        fused = BAR.rules(d)
        if ahead:
            with open(os.path.join(d, 'said.txt'), 'w') as f:
                f.write(said.getvalue())
            os.makedirs(ahead)
            for x in os.listdir(d):
                os.replace(os.path.join(d, x), os.path.join(ahead, x))
    return fused


def done_now(job, work, fused, voices, answers, earlier, ahead=None, how=()):
    """for the reply, before the run goes on: what this answer makes of the bars it gives a length to or writes a note in, read off the piece put together
    with the answers as they are now stored (fused again where a length is new); in the bar numbers the answer was given in. And whose reading a system
    has its bars from that the user gave another number of bars -> sentences
    ahead: a folder that fusion is left in, for the step of run.py that follows (run.taken_ahead); how: the options that step runs fuse.py with"""
    import export
    fused = playing_order.with_rests(dict(fused, systems=[dict(s) for s in fused['systems']]), earlier); slots = playing_order.slots(fused['systems']); new = lambda kind: {k for k, v in (answers.get(kind) or {}).items() if v != (earlier.get(kind) or {}).get(k)}
    lengths, counts, notes = new('lengths'), new('counts'), {k.partition('@')[0] for k in new('notes')}
    gone = leave_out.numbers(answers.get('order'), slots); gone = gone if gone - leave_out.numbers(earlier.get('order'), slots) else set()
    if not lengths and not notes and not gone and not counts:
        return []
    changed = [k for k in ('counts', 'joins', 'cuts') if answers.get(k) != earlier.get(k) and (answers.get(k) or earlier.get(k))]
    if changed:          # the piece of now and the one to come do not have the same bars
        told = [] if not counts else bar_counts.came_to(fused['systems'], put_together(job, work, ahead, how, 'the number of bars')['systems'], answers['counts'], counts) if changed == ['counts'] else [
            'whether a reading has the number of bars you gave, and what becomes of the numbers of the bars after it, is not worked out here, for this answer also puts systems together or apart: see report.md after the next run']
        return told if not lengths and not notes and not gone else told + ['what this makes of the notes in the bars you named is not worked out here, for the systems or their bars are counted anew with this answer: see report.md after the next run']
    if lengths:
        fused = playing_order.with_rests(put_together(job, work, ahead, how, 'the length'), earlier)
    voices = dict(voices, systems=[dict(v, staves=[{k: x for k, x in r.items() if k not in as_read.BY_BAR} for r in v['staves']]) for v in voices['systems']])
    # the crossings (swaps) go with the notes as in voices.py. They say which line a note goes to; they would matter here only where they changed
    # whether a written note finds a free line, and no such bar is known (none in 34519 made at random)
    questions.apply_answers([v['staves'] for v in voices['systems']], fused['systems'], {k: answers.get(k) for k in ('notes', 'swaps')})
    ns = {n for n, k in enumerate(slots, 1) if k in lengths}
    told = as_read.told(fused, voices, ns) if ns else []
    told += as_read.left_out(fused, voices, gone) if gone and all(s.get('repeats') for s in fused['systems']) else []
    if (answers.get('systems') or {}) != (earlier.get('systems') or {}):          # who sings what is another now: voices.py has not been through it
        return told
    for x, k in export.written_in_no_line(fused, voices, answers.get('order'), answers.get('unpitched')) if notes else ():
        if slots[x['bar'] - 1] in notes:
            told.append(f'bar {x["bar"]}, beat {F(x["onset"]) + 1}: {x["note"]} is in the file of {x["voice"]}, but not in {"the files of its lines nor in " * (k > 1)}all.mid: {x["voice"]} has {k} line{"s" * (k > 1)}, and '
                        + ('all of them have' if k > 1 else 'it has') + ' a note at that moment')
    return told


class NotRead(Exception):
    """the model did not read the words it was given; the text says why, to stand after "the model that reads other words" (not_read)"""


MAY_LACK = {*questions.SETTINGS, 'settings', 'group', 'staves_now', 'pages', 'systems'}          # asked for, and read as nothing said where it is left out


def of_form(value, schema):
    """whether what a model wrote can be used: it has the form it was asked for (the part of JSON schema used here), but for MAY_LACK"""
    kind = schema['type']
    if kind == 'object':
        return isinstance(value, dict) and set(schema.get('required', ())) - MAY_LACK <= set(value) and all(of_form(v, schema['properties'][k]) for k, v in value.items() if k in schema['properties'])
    if kind == 'array':
        return isinstance(value, list) and all(of_form(v, schema['items']) for v in value)
    return isinstance(value, {'string': str, 'boolean': bool, 'integer': int}[kind]) and ('enum' not in schema or value in schema['enum'])


def ask_model(host, model, prompt, timeout, schema, longest):
    """guide.ask, with whatever may go wrong on the way told as NotRead: there is no server, it answers with an error, or with something else than was asked for"""
    late = f'gave no answer within {timeout} seconds'
    try:
        got = guide.ask(host, model, prompt, timeout, schema, None, longest)
    except urllib.error.HTTPError as e:
        try:
            why = str(json.loads(e.read())['error'])[:200]
        except Exception:
            why = str(e.reason)
        raise NotRead(f'answered with an error ({e.code}: {why})')
    except TimeoutError:
        raise NotRead(late)
    except (OSError, http.client.HTTPException) as e:
        raise NotRead(late if isinstance(getattr(e, 'reason', None), TimeoutError) else f'cannot be reached now (no Ollama server answers at {host})')
    except (ValueError, KeyError, TypeError):
        raise NotRead('gave an answer that cannot be read')
    if not of_form(got, schema):
        raise NotRead('gave an answer that cannot be read')
    return got


# forms that are taken as they stand, one of each kind, for the user whose other words were not read (NotRead)
AS_IT_STANDS = ('L2: S+A, T+B, piano, piano', 'bar 12 note 3 A set G4', 'bar 12 is 3 beats long', 'repeat 113-120 x3', 'tempo 72')


def not_read(words, why, taken):
    return (f'NOT APPLIED: "{words}" is in no form that is taken as it stands, and the model that reads other words {why}. Nothing was done with these words'
            + ('; what else you said was taken and is listed above' if taken else '') + '. They can be written in a form that needs no model, with the numbers and names of this piece: '
            + ' / '.join(AS_IT_STANDS) + ' (the questions and the end of questions.md show more); if they only say that the reading is right, run with --go. Or give them again when Ollama runs')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('said'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--timeout', type=int, default=600)
    ap.add_argument('--ahead', help='for run.py: a folder that is not there, to leave the fusion made for the reply in')
    ap.add_argument('--lang'); ap.add_argument('--pages')          # for run.py: what it runs fuse.py with
    a = ap.parse_args()
    from common import load_job, wpath
    page = os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out', 'questions.md')
    own = filled_in(a.said, open(page).read() if os.path.exists(page) else a.said)
    if own is not None:
        print('The whole page of questions was handed in. ' + ('Read is only what is not printed on it:' if own else 'Nothing on it differs from what was printed, so there is no answer in it: nothing is changed. '
              'What is offered to be copied counts once it stands under Answer.'))
        for x in own:
            print(f'  {x}')
        if not own:
            return
        a.said = '\n'.join(own)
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
    state_of = lambda: json.dumps([out.get('voices') or {}, out.get('systems') or {}, out.get('swaps') or {}, out.get('notes') or {}, out.get('joins') or [], out.get('cuts') or [], out.get('order') or {}, out.get('rests') or {}, out.get('octaves') or {}, out.get('lengths') or {}, out.get('counts') or {}, out.get('fermatas') or {}, out['reading_options'], out.get('settings') or {}, out.get('timbres') or {}], sort_keys=True)
    before = state_of(); was = places.entries(out); earlier = copy.deepcopy(out)
    open_bad, said = without_stand_ins(a.said)
    aside_told, aside_bad, said = set_aside(said, fused, out)
    anew = {}; join_told, join_bad, said = joined_systems(said, fused, out, questions.image_tops(work), anew)
    cut_told, cut_bad, said = system_cuts.take(said, fused, out, questions.image_tops(work), anew)
    later, said = system_cuts.later(said, fused['systems'], anew); join_told, join_bad = join_told + cut_told + system_cuts.by_the_old(anew) + later, join_bad + cut_bad
    counted, said = bar_counts.take(said)          # laid down last: all else is said by the bars as they are now
    octave_told, octave_bad, said = octaves(said, fused, out)
    rest_told, rest_bad, said = playing_order.take_rests(said, fused['systems'], out)
    said, place_bad = playing_order.by_number(said, fused['systems'])          # the forms after this one take a bar by its number
    long_told, long_bad, said = breves.take(said, fused['systems'], out)
    ferm, said = fermata.take(said)          # laid down when it is known who sings which staff
    order_told, order_bad, said = playing_order.take(said, fused['systems'], out)
    out_told, out_bad, said = leave_out.take(said, fused['systems'], out)
    tempo_told, tempo_bad, said = tempos.take(said, out)
    order_told, order_bad = octave_told + rest_told + long_told + order_told + out_told + tempo_told, octave_bad + rest_bad + place_bad + long_bad + order_bad + out_bad + tempo_bad
    # what is said of the staves is laid down first, the more exact later (lines_of): what is said of some bars is checked against it
    base = copy.deepcopy(out.get('systems') or {}); trial = copy.deepcopy(out); left = names_over.take(said, fused['systems'], voices, trial, staff_name, NAME.match)[2]
    ones, _, left = one_staff(left, fused, trial)
    lines = lines_of([r for r in written_out(bar_changes(left, fused, voices, trial, trying=True)[2], voices)[0] if not place_rename(r, voices, copy.deepcopy(out))[1]], ones, fused, voices); odd = [x for pair in at_odds(lines) for x in pair]
    lay_down([x for x in lines if x not in odd], base, fused, voices, out)
    part_told, part_bad, said = names_over.take(said, fused['systems'], voices, out, staff_name, NAME.match)
    staff_told, staff_bad, said = one_staff(said, fused, out); staff_told, staff_bad = part_told + staff_told, part_bad + staff_bad
    bar_told, bar_bad, said = bar_changes(said, fused, voices, out)
    now = dict(voices, systems=[dict(v, staves=row) for v, row in zip(voices['systems'], was_is.rows_of(fused['systems'], voices, out))])
    ferm_told, ferm_bad = fermata.put(ferm, fused['systems'], now, out, staff_name); bar_told, bar_bad = ferm_told + bar_told, ferm_bad + bar_bad
    bar_told, bar_bad = aside_told + join_told + order_told + staff_told + bar_told, open_bad + aside_bad + join_bad + order_bad + staff_bad + bar_bad
    written, rest = written_out(said, voices); unasked = {}
    if (written or bar_told or bar_bad or counted) and not re.search(r'\w', rest):
        # all of the answer is corrections written out: nothing is left for the model to read
        ans = dict(voices=[], renames=[], reading_options=out['reading_options'], settings={}, confirmed=False, unclear=[])
    else:
        model = lambda prompt, schema, longest: ask_model(a.host, a.model, prompt, a.timeout, schema, longest)
        words = re.sub(r'\s+', ' ', re.sub(r'(?:\s*[;；]\s*)+', '; ', rest)).strip(' ;'); taken = bool(written or bar_told or counted)
        ask = (PROMPT.replace('{reading}', text).replace('{state}', state).replace('{said}', rest.strip())
               .replace('{options}', ', '.join(out['reading_options']) or 'none')
               .replace('{settings}', '\n'.join(f'  "{k}" (now: {questions.setting(out, k) or d.get("shown", "")}): {d["about"]}'
                                                 + (f'. One of: {", ".join(d["values"])}' if d['values'] else '') for k, d in questions.SETTINGS.items()))
               .replace('{known}', '\n'.join(f'  "{k}": {d}' for k, d in omr.SWITCHES.items())))
        try:
            ans, silent = model(ask, SCHEMA, 3000), None
        except NotRead as e:          # what was taken as it stands holds all the same
            silent = not_read(words, e, taken)
            ans = dict(voices=[], renames=[], reading_options=out['reading_options'], settings={}, confirmed=False, unclear=[])
        ans['settings'], unasked = settings_said(ans.get('settings'), rest)
        if 'tempo' in ans['settings'] and tempos.another_note(rest):          # a number without the note it counts would be played as quarter notes
            number = ans['settings'].pop('tempo'); ans['unclear'].append(f'the tempo {number}: which note it counts is not taken from other words. Please write it as "tempo half = {number}", with the note that is printed')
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
        if silent is None and nothing_of(ans, out['reading_options'], bool(OF_BARS.search(rest))):          # and it does not say so itself
            ans['unclear'] = [rest.strip()]
        if ans['unclear']:
            try:
                told, ans['unclear'] = in_forms(ans['unclear'], rest.strip(), qs, fused['systems'], voices, out, lambda prompt, schema: model(prompt, schema, 1000), anew)
                bar_told += told
            except NotRead as e:          # it read the words once, and could not say these in the forms: what it did make of them is told apart from what was taken as it stands
                by_model = [f'{v["voice"]}: {v["kind"]}' for v in ans['voices'] if v['kind'] != 'not mentioned' and v['voice'] in known]
                by_model += [f'{r["layout"]}: {", ".join(r["names"])}' for r in ans['renames']] + [f'{k}: {v}' for k, v in ans['settings'].items() if v] + [f'{x["staff"]}: {x["sound"]}' for x in ans.get('percussion') or [] if x['sound']]
                ans['unclear'] = [not_read(x, e, bool(taken or by_model)) for x in ans['unclear']]
                bar_told.append('Read by the model from your own words, not taken as they stand: ' + ('; '.join(by_model) or 'nothing'))
            if astray and rest.strip() in ans['unclear']:        # no: then the user is told why it could not be placed
                ans['unclear'].remove(rest.strip()); ans['renames'] += astray
        ans['unclear'] += [silent] if silent else []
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
    for v in [v for v in ans['voices'] if anew and v.get('bars') and v['kind'] != 'not mentioned' and v['voice'] in known]:        # kept by number, and the new numbers are not known yet: nothing of it is laid down
        ans['voices'].remove(v); bar_told.append(system_cuts.not_now(f'{v["voice"]}: {v["kind"]}, bars {v["bars"]}', anew))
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
    placed, done = [], []
    ans['unclear'] += ['NOT APPLIED: ' + b for b in bar_bad]
    for r in ans['renames']:
        told, why = place_rename(r, voices, copy.deepcopy(out))
        if told:
            done.append(r)
            for n in r['names']:            # an instrument the user named sounds as that instrument, where the name is one
                if staff_name(n).startswith('instrument:'):
                    try:
                        gm.program(staff_name(n)[11:]); out['timbres']['instrument'] = staff_name(n)[11:]
                    except ValueError:
                        pass
        else:
            ans['unclear'].append('NOT APPLIED: ' + why)
    apart = lay_bars(bar_told, base, fused, out)
    for x, y in apart:
        ans['unclear'].append(f'NOT APPLIED: "{x}" and "{y}" speak in part of the same bars and do not say the same, and neither lies wholly inside the other. Neither is used: please say who sings which bars')
    bar_told = [x for x in bar_told if not any(x is v for pair in apart for v in pair)]
    lines = lines_of(done, bar_told, fused, voices)
    for x, y in at_odds(lines):
        x['void'] = y['void'] = True
        ans['unclear'].append(f'NOT APPLIED: {x["text"]} and {y["text"]} are about the same place and do not say the same. Neither is used: please give the one that holds')
    if not base and not bar_told:            # nothing but whole systems: written where it always stood in the file
        out.pop('systems', None)
    by = lay_down(lines, base, fused, voices, out); void = {x['at'] for x in lines if x.get('void') and not x['r']}
    placed += parts_hold([x for i, x in enumerate(bar_told) if i not in void], fused, voices, out) + said_back(lines, by, voices, out)
    then = dict(voices, systems=[dict(v, staves=row) for v, row in zip(voices['systems'], was_is.rows_of(fused['systems'], voices, out))])
    placed += staves_there([x for i, x in enumerate(bar_told) if i not in void], fused, [v['staves'] for v in then['systems']], out)
    placed += [f'{x}. This came with the answer: the run stops for it once' for x in questions.clashes(out, then)]
    placed += [f'{x}. This was so before the answer too: the run does not stop for it' for x in questions.clashes(out, then, stood=True)]
    for x in ans.get('percussion') or []:
        if x['staff'] in percussion and x['sound']:
            out['timbres'][x['staff']] = x['sound']; placed.append(f'percussion staff {x["staff"]} sounds as {x["sound"]}')
    out['reading_options'] = sorted(set(ans['reading_options']) & set(omr.SWITCHES))
    ans['unclear'] += [f'setting {b}' for b in questions.take_settings(out, ans.get('settings'))]
    ans['unclear'] += [f'NOT APPLIED: {k} = {v}, which the answer does not speak of' for k, v in unasked.items() if v != questions.setting(out, k)]
    names = list(named_now(voices, [v['staves'] for v in then['systems']], out)); only = (out.get('order') or {}).get('only') or []
    for x in [x for x in only if x not in ((earlier.get('order') or {}).get('only') or [])]:         # said of a voice there is not: not kept
        gone = [v for v in x['voices'] if not playing_order.singers(v, names)]
        if gone:
            ans['unclear'].append(f'NOT APPLIED: who sings only {playing_order.said_times(x["times"])}: there is no voice {", ".join(gone)} (voices: {", ".join(names)})')
            placed = [p for p in placed if not p.startswith(', '.join(gone) + ': bar')]
            x['voices'] = [v for v in x['voices'] if v not in gone]; only.remove(x) if not x['voices'] else None
    # what was in force before and no longer comes about with this answer, or only one part of it without another
    was_undone = playing_order.undone(fused['systems'], earlier.get('order'), names)
    ans['unclear'] += [f'NOT APPLIED with this answer: {x}' for x in playing_order.undone(fused['systems'], out.get('order'), names) if x not in was_undone]
    count_told, count_bad = bar_counts.lay_down(counted, fused['systems'], out)
    placed += count_told; ans['unclear'] += ['NOT APPLIED: ' + b for b in count_bad]
    changes = was_is.lines(earlier, out, fused['systems'], voices)      # in the bar numbers the answer was given in
    recounted = playing_order.rests_done(fused, out, bool(anew), bool(counted))          # the last thing done: every number above is one of the old count
    placed += [recounted] if recounted else []
    now = places.entries(out)
    moved = {k: v for k, (v, _) in was.items()} != {k: v for k, (v, _) in places.entries(held).items() if k not in lost}          # some are written down by other names now: then all are for the systems as they are
    places.given_again(work, [k for k in now if moved or k not in was or now[k][0] != was[k][0]])
    # an answer that changes settings is shown back before the run goes on: only a bare "yes" confirms
    changed = state_of() != before
    out['confirmed'] = bool(ans['confirmed']) and not ans['unclear'] and not changed
    out['unclear'] = ans['unclear']
    placed += [f'{lost[x]}. It is not kept any longer: what you said of another place has its name now' for x in places.with_these(out, held, lost)]
    dump_atomic(answer_form.put_back(out, unread), os.path.join(os.path.dirname(os.path.abspath(a.job)), 'answers.json'), ensure_ascii=False, indent=1)
    came = done_now(a.job, work, fused, voices, out, earlier, a.ahead, [x for k in ('lang', 'pages') if getattr(a, k) for x in ('--' + k, getattr(a, k))])
    placed += came; changes = bar_counts.not_used(changes, came)
    print('Understood from your answer:')
    for name, by_user in named_now(voices, [v['staves'] for v in then['systems']], out).items():
        v = kinds.get(name)
        print(f'  {name}: ' + (f'{v["kind"]}' + (f', group "{v["group"]}"' if v['group'] else '') + (f', bars {v["bars"]}' if v['bars'] else '')
                               + (', sounds as a drum' if v['kind'] == 'rhythm without pitch' else f', sounds as {v.get("timbre") or "piano (default)"}')
                               if v else 'on the staves you named' if by_user else 'as read (not mentioned)'))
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
    print('  confirmed: go on' if out['confirmed'] else '  settings changed: check the lines above, then run with --go, or answer again' if changes
          else '  not confirmed yet: run with --go when this is right, or answer again')


if __name__ == '__main__':
    main()
