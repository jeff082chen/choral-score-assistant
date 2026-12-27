"""What the page says elsewhere about who sings a staff no name was read for: the words over the system, the other systems, a "D" alone.
Said under the question that asks for the names of a layout (questions.py), with a line to copy. No name is changed on their account."""
import re
import rules


def places_said(at):
    """[(page, number on the page), ...] -> 'page 1: 2, 3; page 4: 1'"""
    return '; '.join(f'page {p}: {", ".join(str(n) for x, n in at if x == p)}' for p in dict.fromkeys(p for p, _ in at))


def words_over(system):
    """-> (the words read above the top staff of this system, the name the first of them that can mean a line of its own would give it) or None"""
    text = ' '.join(((system.get('evidence') or {}).get('text_above') or '').replace('"', "'").replace('`', "'").split()); found = []
    for name in ('Solo', 'Descant', 'Small Group'):
        for w in rules.words('solo-printed-over', name):
            m = re.search(rf'(?<!\w){w}(?!\w)' if w.isascii() else w, text, re.I)
            found += [(m.start(), name)] if m else []
    if not found:
        return None
    at, name = min(found); a = max(0, at - 30)
    return ('...' if a else '') + text[a:at + 40] + ('...' if len(text) > at + 40 else ''), name


def voice_rows(system):
    return [k for k, x in enumerate(system['staves']) if x['role'] == 'voice']


def hints(systems, numbers, mine):
    """what to say about the layout the systems `mine` (their indices) have; numbers: the number of each system on its page
    -> [[the sentence, {staff, from 0: its name}, the one system the line is for, '' for all, or None: the name is not sure enough for a line to copy]];
    no names: the sentence has it all"""
    out = []; rows = systems[mine[0]]['staves']; vst = voice_rows(systems[mine[0]]); place = lambda i: f'page {systems[i]["page"]} system {numbers[i]}'
    over = {i: words_over(s) for i, s in enumerate(systems)}; read = lambda at: '; '.join(f'{place(i)} "{over[i][0]}"' for i in at)
    if rules.on('solo-printed-over') and vst and vst[0] == 0:
        at = [i for i in mine if over[i]]; name = over[at[0]][1] if at else ''
        if name and name.lower() not in '+'.join(rows[0]['voices']).lower():
            out.append([f'Read above the top staff: {read(at)}. That can mean that staff 1 is a line of its own, or that one of the voices sings a few bars alone; then it says nothing about who staff 1 is. Please look on the page. If it is a line of its own', {0: name}, None])
    if rules.on('solo-before'):
        was = {}
        for i in mine:
            j = next((j for j in range(i - 1, -1, -1) if j not in mine and len(voice_rows(systems[j])) == len(vst)), None)
            for k, m in zip(vst, voice_rows(systems[j]) if j is not None else ()):
                v = systems[j]['staves'][m]['voices']
                if len(v) == 1 and 'solo' in v[0].lower() and v != rows[k]['voices']:
                    was.setdefault((k, v[0]), []).append((i, j))
        for (k, name), pairs in was.items():
            out.append([f'In the last system before with as many voice staves and another layout, the staff in the place of staff {k + 1} is {name} ('
                        + '; '.join(f'{place(j)}, before {place(i)}' for i, j in pairs) + '). If it is the same line here', {k: name}])
    if rules.on('descant-letter'):
        for k in vst:
            at = [i for i in mine if re.fullmatch(r'D\.?', (((systems[i].get('evidence') or {}).get('staves') or [{}] * len(rows))[k].get('label') or '').strip())]
            if at:
                out.append([f'Beside staff {k + 1} a "D" alone is read ({places_said([(systems[i]["page"], numbers[i]) for i in at])}). It can stand for Descant, a line of its own above the sopranos. If it does', {k: 'Descant'}])
    if rules.on('brace-with-words'):
        for k in range(len(rows) - 1):
            at = [i for i in mine if (((systems[i].get('evidence') or {}).get('staves') or [{}] * len(rows))[k]).get('braced') and {rows[k]['role'], rows[k + 1]['role']} & {'voice'}]
            if at:
                out.append([f'In the picture a brace joins staves {k + 1} and {k + 2}, as at a piano ({places_said([(systems[i]["page"], numbers[i]) for i in at])}). A few words were read under '
                            'them, so they are not taken for one. If they are the piano', {k: 'piano', k + 1: 'piano'}, f' p{systems[at[0]]["page"]} s{numbers[at[0]]}' if len(at) == 1 < len(mine) else ''])
    if rules.on('percussion-elsewhere'):
        for k in vst:
            at = [i for i, s in enumerate(systems) if len(s['staves']) == len(rows)
                  and ((((s.get('evidence') or {}).get('staves') or [{}] * len(rows))[k]).get('clef') or ['?'])[0] == 'percussion']
            if at:
                out.append([f'In other systems with as many staves, staff {k + 1} has a percussion clef ({places_said([(systems[i]["page"], numbers[i]) for i in at])}). '
                            + ('If it is the same staff here' if len(mine) == 1 else f'If it is the same staff in one of the systems here, answer for that system alone, as said at the end, with {k + 1}=percussion.'),
                            {k: 'percussion'} if len(mine) == 1 else {}])
    if rules.on('staff-more-elsewhere'):
        for k in vst:
            here = rows[k]['voices']
            for x in here if len(here) > 2 else ():         # what is left shares a staff there as it does here: S+A with a solo, not S with A
                own = lambda s: next((m for m in voice_rows(s) if s['staves'][m]['voices'] == [x]), None)
                at = [i for i, s in enumerate(systems) if len(voice_rows(s)) == len(vst) + 1 and own(s) is not None
                      and any(set(here) - {x} == set(r['voices']) for r in s['staves'])]
                if at:
                    top = [i for i in at if over[i] and own(systems[i]) == 0]
                    out.append([f'Staff {k + 1} is taken for {"+".join(here)}. Other systems have one voice staff more, and there {x} has a staff of its own ({places_said([(systems[i]["page"], numbers[i]) for i in at])})'
                                + (f'; read above that staff: {read(top)}' if top else '')
                                + f'. Without an answer the file of {x} gets the notes of staff {k + 1} of this layout as well. If {x} does not sing here', {k: '+'.join(v for v in here if v != x)}])
    return out


def lines(q, layout):
    """the hints of a question as questions.md shows them, each with the names it gives"""
    out = []
    for said, names, *one in q.get('hints') or ():
        out.append(f'{said}: {", ".join(f"staff {k + 1} is {v}" for k, v in sorted(names.items()))}' + (f' (in {layout}{one[0]} alone)' if one and one[0] else '') + '.' if names else said)
    return out


def names_of(q):
    """what the line of the question is filled in with -> (the one system it is for or '', {staff, from 0: name}); None where no hint gives
    names, or where one is not sure enough, or they are for other systems or name a staff in two ways: the user chooses then"""
    given = [((one or [''])[0], names) for _, names, *one in q.get('hints') or () if names]; got = {}
    for at, names in given:
        if at is None or at != given[0][0] or any(got.get(k, v) != v for k, v in names.items()):
            return None
        got.update(names)
    return (given[0][0], got) if given else None
