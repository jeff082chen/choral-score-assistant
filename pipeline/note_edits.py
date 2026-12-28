"""Notes the user writes by hand (answers.json "notes"), where several voices share a staff: only the voice that was named is changed.

    bar 12 note 3 A set G4              the third note of A
    bar 12 note 3 A change E4 to G4     of the notes A has there, the one read as E4
    bar 12 note 3 A drop [E4], add E4;  bar 12 beat 2.5 A insert E4 len 0.5

What the staff holds is dealt out to its voices first (export.build), and the change is made in what the voice got. On a staff of one voice the change
is made in the staff (export.by_hand), as ever. An answer kept from before voices were kept with it changes every voice of the staff, as it did when it
was given; the report says so. Pitches are as they sound."""
import re
from fractions import Fraction as F

STEP = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
midi = lambda p: 12 * (int(p[2]) + 1) + STEP[p[0]] + int(p[1])
name = lambda p: p[0] + ('#' * p[1] if p[1] > 0 else 'b' * -p[1]) + ('' if p[2] is None else str(p[2]))
PITCH = r'[A-Ga-g][#b♯♭]{0,2}(?:\d(?!\d))?(?![A-Za-z0-9])'          # with its octave or without


def pitches(text):
    """the notes of a text: [step, alteration, octave or None]"""
    return [[st.upper(), sum({'#': 1, '♯': 1, 'b': -1, '♭': -1}[x] for x in acc), int(o) if o else None] for st, acc, o in re.findall(r'([A-Ga-g])([#b♯♭]{0,2})(\d)?', text or '')]


def nearest(p, to):
    """a note named without its octave, in the octave that brings it nearest to the note `to`; None where two are as near"""
    at = sorted((abs(midi([*p[:2], o]) - midi(to)), o) for o in range(0, 10))
    return None if at[0][0] == at[1][0] else [*p[:2], at[0][1]]


def owner(role, x):
    """the voice of a staff shared by several (role: what the staff is at that moment) that an edit is of; None: it is made in the staff"""
    return x['voice'] if len(role['voices']) > 1 and x.get('voice') in role['voices'] else None


def change(events, x, inserted=()):
    """an edit made in what one voice got of a staff in a bar. events: those of the voice from that staff, each with `written`, where its note is written
    (a grace note before it takes a part of its time) -> the events after it"""
    on, new = F(x['onset']), [tuple(p) for p in x.get('pitches') or []]; of = midi(x['of']) if x.get('of') else None
    if x['op'] == 'insert':
        return events + list(inserted)
    at = [e for e in events if e['written'] == on]; main = [e for e in at if not e['grace']]
    if of is not None:
        main = [e for e in main if any(p == of for p, _ in e['notes'])][:1]
    for n, e in enumerate(main):
        kept = list(e['notes']) if x['op'] == 'add' else [(p, t) for p, t in e['notes'] if of is not None and p != of]
        came = [p for p in new if midi(p) not in [q for q, _ in kept]] if n == 0 else []
        fresh = {midi(p) for p in came} - {q for q, _ in e['notes']}
        e['hand'] = e['hand'] | fresh if x['op'] == 'add' or len(fresh) < len(new) else set()          # as in export.by_hand
        e['notes'] = sorted(kept + [(midi(p), False) for p in came], key=lambda z: -z[0])
        e['spell'] = {**e['spell'], **{midi(p): p for p in came}}; e['unsure'] = e['unsure'] & {q for q, _ in kept}; e['added'] = e['added'] & {q for q, _ in kept}
    left = [e for e in at if not e['grace'] and e['notes']]
    return [e for e in events if e['notes'] and (e['written'] != on or left)]


class Heard:
    """what each voice has, as the program reads it: for the reply to an answer about one note"""
    def __init__(self, fused, voices, answers):
        import as_read, export, playing_order, questions
        rows = [[{k: x for k, x in r.items() if k not in (*as_read.BY_BAR, 'changes')} for r in v['staves']] for v in voices['systems']]
        # the rows of voices.json hold what earlier answers made of them; with those in force now, the places a voice changes staff are all in `answers`
        for row, v in zip(rows, voices['systems']):
            for x, r in zip(row, v['staves']):
                if r.get('changes') and not r.get('answered'):
                    x['changes'] = r['changes']
        questions.apply_answers(rows, fused['systems'], answers)
        on = dict.fromkeys([*voices['voices'], *(n for row in rows for r in row for y in [r, *(r.get('changes') or [])] for n in y.get('voices') or [])])
        self.fused, self.at = fused, playing_order.slots(fused['systems'])
        self.per = export.build(fused, dict(voices, voices=list(on), systems=[dict(v, staves=row) for v, row in zip(voices['systems'], rows)]), None)[1]

    def of(self, voice, si, k, col):
        """the notes a voice has from staff k in bar col of system si: [(where it is written, the note, whether it is known to be its own)]; of a cross head: None for the note"""
        s = self.fused['systems'][si]; n = self.at.index(f'p{s["page"]}.s{s["system"]}.b{col}')
        return [(e['written'], e['spell'].get(p), p not in e['unsure']) for e in self.per[voice][n] if e['staff'] == k and not e['grace'] for p, _ in e['notes']]
