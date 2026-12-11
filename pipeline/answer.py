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
import argparse, collections, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skill', 'scripts')]
import gm, guide, omr, questions

SCHEMA = dict(type='object', required=['voices', 'renames', 'reading_options', 'settings', 'confirmed', 'unclear'], properties=dict(
    settings=dict(type='object', required=list(questions.SETTINGS), properties={
        k: dict(type='string', **(dict(enum=[''] + d['values']) if d['values'] else {})) for k, d in questions.SETTINGS.items()}),
    voices=dict(type='array', items=dict(type='object', required=['voice', 'kind', 'group'], properties=dict(
        voice=dict(type='string'), kind=dict(type='string', enum=['sung', 'voice imitating an instrument', 'rhythm without pitch', 'instrument', 'not mentioned']),
        bars=dict(type='string'), group=dict(type='string'), timbre=dict(type='string', enum=[''] + gm.NAMES)))),
    renames=dict(type='array', items=dict(type='object', required=['layout', 'names'], properties=dict(
        layout=dict(type='string'), names=dict(type='array', items=dict(type='string'))))),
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
- "renames": only if the user says the names of the staves are wrong: the layout as written above and the right
  names, one per staff ("piano" and "instrument" are allowed names).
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


def reading(fused, voices, qs):
    lay = collections.OrderedDict()
    for s, v in zip(fused['systems'], voices['systems']):
        lay.setdefault(questions.layout_key(v['staves']), []).append(s['page'])
    L = [f'Voices: {", ".join(voices["voices"])}', 'Layouts (staves top to bottom; v: voice, k: keyboard, i: instrument):']
    L += [f'- "{k}" on pages {min(p)}-{max(p)} ({len(p)} systems)' for k, p in lay.items()]
    words = collections.Counter(); n = collections.Counter()
    for v in voices['systems']:
        for x, e in zip(v['staves'], (v.get('evidence') or {}).get('staves') or []):
            for name in x['voices']:
                n[name] += 1; words[name] += bool(e.get('lyrics'))
    L += ['Staves with words under them: ' + ', '.join(f'{v} {words[v]} of {n[v]} systems' for v in voices['voices'])]
    if qs:
        L += ['Open questions:'] + [f'- page {q["page"]}: {q["note"]}' for q in qs]
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('said'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--timeout', type=int, default=600)
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    fused = json.load(open(os.path.join(work, 'fused.json'))); voices = json.load(open(os.path.join(work, 'voices.json')))
    qp = os.path.join(work, 'questions.json')
    text = reading(fused, voices, json.load(open(qp)) if os.path.exists(qp) else [])
    known = set(voices['voices'])
    out = questions.load_answers(a.job)
    state = '\n'.join(f'- {n}: kind "{v["kind"]}", group "{v.get("group", "")}", bars "{v.get("bars", "")}", timbre "{v.get("timbre", "")}"'
                      for n, v in (out.get('voices') or {}).items()) or '(none)'
    for v in (out.get('voices') or {}).values():       # the same form as what is stored below
        v['timbre'] = '' if v['kind'] == 'rhythm without pitch' else v.get('timbre') or ''
    out['reading_options'] = sorted(out.get('reading_options') or [])
    before = json.dumps([out.get('voices') or {}, out.get('layouts') or {}, out['reading_options'], out.get('settings') or {}], sort_keys=True)
    ans = guide.ask(a.host, a.model, PROMPT.replace('{reading}', text).replace('{state}', state).replace('{said}', a.said)
                    .replace('{options}', ', '.join(out['reading_options']) or 'none')
                    .replace('{settings}', '\n'.join(f'  "{k}" (now: {questions.setting(out, k) or d.get("shown", "")}): {d["about"]}'
                                                      + (f'. One of: {", ".join(d["values"])}' if d['values'] else '') for k, d in questions.SETTINGS.items()))
                    .replace('{known}', '\n'.join(f'  "{k}": {d}' for k, d in omr.SWITCHES.items())),
                    a.timeout, SCHEMA, None, 2000)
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
    for r in ans['renames']:
        if len(r['names']) == len(r['layout'].split()):
            out.setdefault('layouts', {})[r['layout']] = ' '.join(r['names'])
    out['reading_options'] = sorted(set(ans['reading_options']) & set(omr.SWITCHES))
    ans['unclear'] += [f'setting {b}' for b in questions.take_settings(out, ans.get('settings'))]
    # an answer that changes settings is shown back before the run goes on: only a bare "yes" confirms
    changed = json.dumps([out.get('voices') or {}, out.get('layouts') or {}, out['reading_options'], out.get('settings') or {}], sort_keys=True) != before
    out['confirmed'] = bool(ans['confirmed']) and not ans['unclear'] and not changed
    out['unclear'] = ans['unclear']
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(a.job)), 'answers.json'), 'w'), ensure_ascii=False, indent=1)
    print('Understood from your answer:')
    for name in voices['voices']:
        v = kinds.get(name)
        print(f'  {name}: ' + (f'{v["kind"]}' + (f', group "{v["group"]}"' if v['group'] else '') + (f', bars {v["bars"]}' if v['bars'] else '')
                               + (', sounds as a drum' if v['kind'] == 'rhythm without pitch' else f', sounds as {v.get("timbre") or "piano (default)"}')
                               if v else 'as read (not mentioned)'))
    for k, n in (out.get('layouts') or {}).items():
        print(f'  layout "{k}" -> {n}')
    for w in out['reading_options']:
        print(f'  also looked for when reading the pages: {omr.SWITCHES[w]} ({w})')
    for k, d in questions.SETTINGS.items():
        print(f'  {k}: {questions.setting(out, k) or d.get("shown", "")}' + ('' if (out.get('settings') or {}).get(k) else ' (default)'))
    for u in ans['unclear']:
        print(f'  NOT understood: {u}')
    print('  confirmed: go on' if out['confirmed'] else '  settings changed: check the lines above, then run with --go, or answer again' if changed
          else '  not confirmed yet: run with --go when this is right, or answer again')


if __name__ == '__main__':
    main()
