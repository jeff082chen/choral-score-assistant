"""Text deliverables (3.0, P0-06): the lyric lines a copy must carry are derived from the SOURCE (inventory systems
marked with lyrics, or the score's own lyrics for MusicXML / manual sources) and the confirmed plan - never from
whatever lyrics_final.json happens to contain. Transcription, alignment, IPA and translation are separate layers,
each with provenance and review state.

text_spec (from the generation plan, deliverable kind "text"): {"parts": [...], "verses": [1], "ipa": true,
"translation": true, "language": "en-GB"}; parts without lyrics are not sung parts and never block.

Line keys: verse 1 = the staff id "PART|PAGE|sSYSTEM" (lyrics.py), verse k > 1 = "PART|PAGE|sSYSTEM|vK".
A line is reviewed with `lyrics.py mark` (evidence: the image compared); its record binds the syllable texts, the
hyphenation, the notes they sit on and the evidence hash - any later change makes it stale.
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import qa


def _index(sc):
    ev = {e['id']: e for e in sc['events']}
    for e in sc['events']:
        for n in e['notes']:
            ev.setdefault(n['id'], e)
    return ev


def line_events(rec, sc):
    """the score events a lyric line lists (event or note ids), in the line's order; None for an id that is gone"""
    ix = _index(sc)
    out = []
    for n in rec.get('notes', []):
        e = ix.get(n.get('id'))
        if e is None or e not in out:
            out.append(e)
    return out


def timing_sig(rec, sc):
    """3.0 (rc3, P0-03): what an alignment depends on besides the ids - onset, duration, voice, staff, ties and
    grace of every listed event, and which event each syllable sits on (with the note order this fixes the
    melismas). A change to any of them makes the alignment and its review stale."""
    from fractions import Fraction as F
    ix = _index(sc)
    def sig(e):
        if e is None:
            return None
        return (e['id'], e['measure'], str(F(e['onset'])), str(F(e['dur'])), str(e['voice']), e['staff'],
                bool(e.get('grace')), bool(e['rest']), tuple(n.get('tie') for n in e['notes']))
    return dict(events=[sig(e) for e in line_events(rec, sc)],
                syllables=[(ix[t['note']]['id'] if t.get('note') in ix else None) for t in rec.get('syllables', [])])


def line_hash(rec, sc=None):
    """review binding of a lyric line: texts, hyphens, note links - and (3.0 rc3) the timing of the sung events
    when the score is given (lyrics.py mark and the release gate always give it)"""
    d = dict(syl=[(t.get('text'), bool(t.get('hy')), t.get('note')) for t in rec.get('syllables', [])],
             notes=[n.get('id') for n in rec.get('notes', [])], partial=bool(rec.get('partial')))
    if rec.get('shared_voices'):
        d['shared_voices'] = sorted(str(v) for v in rec['shared_voices'])
    if sc is not None:
        d['timing'] = timing_sig(rec, sc)
    return qa.sha(d)


def sibling_listed(lyrics, sid):
    """3.0.0-rc4 (P1-01): event ids listed by the OTHER lines of the same staff and system (part|page|sN and its
    '|vN' lines) - a divisi voice with its own printed text line (Bass 2 'Woo' under Bass 1's words) is covered
    there, not by the upper voice's line"""
    base = '|'.join(sid.split('|')[:3])
    out = set()
    for k, r in (lyrics or {}).items():
        if k == sid or k.startswith('_') or '|'.join(k.split('|')[:3]) != base:
            continue
        for n in r.get('notes', []):
            out.add(n.get('id'))
    return out


def unlisted_sung_events(rec, sc, part, others=None):
    """3.0 (rc3, P0-03): the expected sung-event set of a line - every non-rest, non-grace event of the part on
    the line's staves in the bars the line spans that is not entirely tied-into - minus the events the line lists.
    A note added or re-timed after alignment shows up here (rc2 checked only that listed ids still existed)."""
    evs = [e for e in line_events(rec, sc) if e is not None]
    if not evs:
        return []
    lo, hi = min(e['measure'] for e in evs), max(e['measure'] for e in evs)
    staves = {e['staff'] for e in evs}
    have = {e['id'] for e in evs}
    # 3.0.0-rc4 (P1-01): divisi on one staff. Events listed by a sibling line (the lower voice's own printed
    # text) are covered there; a voice the line declares as singing ITS words ("shared_voices", set when the line
    # is reviewed: lyrics.py mark --shared-voices 2) is covered by this line. Anything else is still reported.
    others = set(others or ())
    for e in sc['events']:
        if any(n['id'] in others for n in e['notes']):
            others.add(e['id'])
    shared = {str(v) for v in rec.get('shared_voices') or []}
    return [e['id'] for e in sc['events'] if e['part'] == part and lo <= e['measure'] <= hi and e['staff'] in staves
            and not e['rest'] and not e.get('grace') and e['notes']
            and not all(n.get('tie') in ('stop', 'continue') for n in e['notes']) and e['id'] not in have
            and e['id'] not in others and str(e['voice']) not in shared]


def ipa_hash(rec):
    return qa.sha([(t.get('text'), t.get('ipa'), t.get('pron'), t.get('ipa_status')) for t in rec.get('syllables', [])])


def sung_parts(sc, sel, lyrics, text_spec, inventory=None):
    """the parts of a text copy: the plan's sung parts, else parts the SOURCE shows with lyrics (inventory
    systems), the score's own lyrics, or lyrics_final.json - the source first, so a part whose lyrics were never
    transcribed is still expected (P0-06)"""
    if text_spec and text_spec.get('parts'):
        from midi import resolve_parts
        return [p for p in resolve_parts(sc, text_spec['parts']) if p in sel]
    have = set()
    if inventory is not None:
        names = {pr['name'] for rec in (inventory.get('pages') or {}).values() if rec.get('class') == 'music'
                 for s in rec.get('systems') or [] for pr in s.get('parts', []) if pr.get('lyrics')}
        have |= {p['id'] for p in sc['parts'] if p['name'] in names}
    have |= {k.split('|')[0] for k in (lyrics or {}) if not k.startswith('_')}
    have |= {e['part'] for e in sc['events'] if e.get('lyrics')}
    return [p for p in sel if p in have]


def expected_lines(sc, sel, mrange, inventory, text_spec, lyrics):
    """{line key: (part, page, system, verse)} the delivery must carry"""
    pname = {p['id']: p['name'] for p in sc['parts']}
    parts = sung_parts(sc, sel, lyrics, text_spec, inventory)
    verses = (text_spec or {}).get('verses') or [1]
    out = {}
    if inventory is not None and inventory.get('pages'):
        lay = {}
        for st in (sc.get('layout') or {}).get('staves', []):
            lay.setdefault((str(st['page']), st['part']), set()).add(st['system'])
        for pg, rec in inventory['pages'].items():
            if rec.get('class') != 'music':
                continue
            for si, s in enumerate(rec.get('systems') or []):
                for pr in s.get('parts', []):
                    if not pr.get('lyrics'):
                        continue
                    for pid in [p for p in parts if pname[p] == pr['name']]:
                        # layout system index of this part on this page: the si-th system the layout knows
                        systems = sorted(lay.get((pg, pid), set()))
                        sy = systems[si] if si < len(systems) else si
                        for v in verses:
                            if v <= int(pr.get('verses', 1)):
                                key = f'{pid}|{pg}|s{sy}' + (f'|v{v}' if v > 1 else '')
                                out[key] = (pid, int(pg), sy, v)
        if mrange:
            pages = {int(sc['measures'][i].get('page') or 0) for i in range(mrange[0], mrange[1] + 1)}
            out = {k: v for k, v in out.items() if v[1] in pages}
        # 3.0.0-rc4 (P1-02): a staff on which the part only rests in this system sings nothing, so no line is
        # expected there - the inventory's "lyrics" flag is per system and also fires on another part's words
        # printed near a resting staff (厝: soprano resting under the bass's words). Needs the layout's bars.
        sung = set()
        bars = {}
        for st in (sc.get('layout') or {}).get('staves', []):
            for m in st.get('measures') or []:
                bars.setdefault((st['part'], int(st['page']), st['system']), set()).add(int(m[0]))
        if bars:
            for e in sc['events']:
                if not e['rest'] and e['notes'] and not e.get('grace'):
                    for (pid, pg, sy), ms in bars.items():
                        if pid == e['part'] and e['measure'] in ms:
                            sung.add((pid, pg, sy))
            out = {k: v for k, v in out.items() if (v[0], v[1], v[2]) not in bars or (v[0], v[1], v[2]) in sung}
        return out
    # MusicXML / manual source: the score's own lyrics say where text is
    for k in (lyrics or {}):
        if not k.startswith('_') and k.split('|')[0] in parts:
            out[k] = (k.split('|')[0], None, None, 1)
    return out


def text_blockers(sc, sel, mrange, lyrics, translation, text_spec, inventory, job_root=None):
    bl = []
    spec = dict(ipa=True, translation=True)
    spec.update(text_spec or {})
    parts = sung_parts(sc, sel, lyrics, spec, inventory)
    if not parts:
        if spec.get('parts'):
            bl.append(dict(code='E_TEXT_NO_LYRICS', message=f'the plan asks for text of {spec["parts"]} but no lyric '
                           'line exists for them'))
        else:
            bl.append(dict(code='E_TEXT_NOTHING', message='no sung part in this delivery: a text copy has nothing to show'))
        return bl
    lyrics = lyrics or {}
    exp = expected_lines(sc, sel, mrange, inventory, spec, lyrics)
    if not exp:
        bl.append(dict(code='E_TEXT_SCOPE', message='no expected lyric line could be derived (inventory systems mark '
                       'no lyrics for these parts?) - a text copy needs the source to say where the text is'))
    ev_ids = {e['id']: e for e in sc['events']}
    tied_in = {e['id'] for e in sc['events'] if e['notes'] and all(n.get('tie') in ('stop', 'continue') for n in e['notes'])}
    missing, unchecked, stale_rev, align_bad, ipa_bad, unlisted = [], [], [], [], [], []
    for key in sorted(exp):
        rec = lyrics.get(key)
        if not rec or not rec.get('syllables'):
            missing.append(key)
            continue
        if any(t.get('status') != 'checked' for t in rec['syllables']):
            unchecked.append(key)
        rv = rec.get('review') or {}
        if rv.get('hash') != line_hash(rec, sc) or qa.evidence_state(job_root, rv.get('evidence')) != 'ok':
            stale_rev.append(key)
        un = unlisted_sung_events(rec, sc, key.split('|')[0], sibling_listed(lyrics, key))
        if un:
            unlisted.append(f'{key} ({len(un)}: {un[:2]})')
        # alignment against the CURRENT score: notes still exist, none tied-into, every syllable on a listed note
        # 3.0: a tied-into note may stay in the line's note list (detect lists every event; a tie added later
        # does not edit the line) - only a SYLLABLE on it is misaligned. Event and note ids both count.
        nids = [n.get('id') for n in rec.get('notes', [])]
        tied_any = tied_in | {n['id'] for e in sc['events'] for n in e['notes'] if n.get('tie') in ('stop', 'continue')}
        note_ids = set(ev_ids) | {n['id'] for e in sc['events'] for n in e['notes']}
        sung = [t.get('note') for t in rec['syllables'] if t.get('text') not in (None, '')]
        if any(i not in note_ids for i in nids) or any(i in tied_any for i in sung) or \
                any(t.get('note') not in nids for t in rec['syllables']) or rec.get('partial'):
            align_bad.append(key)
        if spec.get('ipa'):
            for t in rec['syllables']:
                if t.get('text') in (None, '', '_'):
                    continue
                if not t.get('ipa') or t.get('ipa_status') not in ('locked', 'sourced'):
                    ipa_bad.append(key)
                    break
    for code, lst, what in (('E_LYRICS_MISSING', missing, 'expected lyric lines absent or empty'),
                            ('E_LYRICS_OCR', unchecked, 'lines with unchecked (OCR / draft) syllables'),
                            ('E_LYRICS_UNREVIEWED', stale_rev, 'lines not reviewed against the print at their current '
                             'text and alignment (lyrics.py mark)'),
                            ('E_LYRICS_ALIGNMENT', align_bad, 'lines whose syllables no longer sit on the current notes '
                             '(notes changed, tied-into, or a --partial line)'),
                            ('E_LYRICS_EVENTS', unlisted, 'lines that do not list every sung event of their bars '
                             '(a note added or re-timed since the alignment - re-align the line)'),
                            ('E_IPA_PENDING', ipa_bad, 'lines with a syllable without sourced / locked IPA')):
        if lst:
            bl.append(dict(code=code, message=f'{len(lst)} {what}: {lst[:4]}'))
    if spec.get('translation'):
        bl += translation_blockers(lyrics, translation, exp)
    return bl


def _line_order(k):
    p_, pg_, s_ = (k.split('|') + ['', '', ''])[:3]
    return (p_, int(pg_) if pg_.isdigit() else 0, s_)


def next_line(lyrics, sid):
    """the same part's next lyric line in reading order (a word hyphenated over a system break goes on there)"""
    part = sid.split('|')[0]
    keys = sorted((k for k in lyrics if not k.startswith('_') and k.split('|')[0] == part), key=_line_order)
    i = keys.index(sid) if sid in keys else -1
    return keys[i + 1] if 0 <= i < len(keys) - 1 else None


def continues_previous(lyrics, sid):
    """True if this line starts by finishing a word hyphenated at the end of the same part's previous line"""
    part = sid.split('|')[0]
    keys = sorted((k for k in lyrics if not k.startswith('_') and k.split('|')[0] == part), key=_line_order)
    i = keys.index(sid) if sid in keys else 0
    prev = (lyrics.get(keys[i - 1]) or {}).get('syllables') if i > 0 else None
    return bool(prev) and bool(prev[-1].get('hy'))


def phrase_source_text(lyrics, anchor, nxt=None):
    sid, _, i = anchor.partition('#')
    syl = (lyrics.get(sid) or {}).get('syllables') or []
    i = int(i or 0)
    j = len(syl)
    if nxt and nxt.partition('#')[0] == sid:
        j = int(nxt.partition('#')[2] or j)
    seg = list(syl[i:j])
    if j == len(syl) and seg and seg[-1].get('hy'):
        # 3.0: the last word runs on into the same part's next line (lyrics.py text keeps it in this phrase)
        nl = next_line(lyrics, sid)
        for t in (lyrics.get(nl) or {}).get('syllables') or [] if nl else []:
            seg.append(t)
            if not t.get('hy'):
                break
    return ''.join(t.get('text', '') + ('' if t.get('hy') else ' ') for t in seg).strip()


def _same_text(a, b):
    # lyrics.py text writes hyphenated words with their hyphens ('lov-ers'), 2.x without: both compare equal
    return ' '.join(a.replace('-', '').split()) == ' '.join(b.replace('-', '').split())


def translation_blockers(lyrics, translation, exp):
    """every syllable of every expected line lies in a translated phrase whose source text is the current text"""
    bl = []
    if not translation or not translation.get('phrases'):
        return [dict(code='E_TRANSLATION_MISSING', message='no translation phrases (lyrics.py text, then translate)')]
    by_sid = {}
    for p in translation['phrases']:
        by_sid.setdefault(p['anchor'].partition('#')[0], []).append(p)
    untranslated, stale, uncovered = [], [], []
    for sid in sorted(exp):
        ps = sorted(by_sid.get(sid, []), key=lambda p: int(p['anchor'].partition('#')[2] or 0))
        n = len((lyrics.get(sid) or {}).get('syllables') or [])
        if n and (not ps or int(ps[0]['anchor'].partition('#')[2] or 0) != 0) and \
                not (lyrics.get(sid) or {}).get('continues') and not continues_previous(lyrics, sid):
            uncovered.append(sid)
        for k, p in enumerate(ps):
            if not (p.get('translation') or p.get('same_as')):
                untranslated.append(p['anchor'])
            src = phrase_source_text(lyrics, p['anchor'], ps[k + 1]['anchor'] if k + 1 < len(ps) else None)
            if p.get('source_text') is not None and p['source_text'] != src:
                stale.append(p['anchor'])
            elif p.get('source_text') is None and p.get('text') is not None and not _same_text(p['text'], src):
                stale.append(p['anchor'])
    for code, lst, what in (('E_TRANSLATION_MISSING', untranslated, 'phrases without a translation'),
                            ('E_TRANSLATION_STALE', stale, 'phrases translated from a text that is no longer the lyric'),
                            ('E_TRANSLATION_COVERAGE', uncovered, 'lyric lines whose start is in no phrase')):
        if lst:
            bl.append(dict(code=code, message=f'{len(lst)} {what}: {lst[:4]}'))
    return bl
