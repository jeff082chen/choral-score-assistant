"""What the user confirmed, and whether it is still what is there (run.py asks before the long steps).

"confirmed": true in answers.json says that the reading is right, but not which reading: with other pages, another language
or another version of the program it would pass a reading nobody has seen. And a range of bars in an answer ("bars": "9-40" of
a voice, "unpitched": "T2:9-40") is kept by number: where the count changes, it names other bars. So the record
(work/kept.json) holds, of the last time the run came to this point:

  reading   what was shown: the pages, the voices, who is on every staff of every system and how many bars it has, what was open, and
            the files that would be made from it (export.files_to_come); None where that is not known
  answers   a digest of answers.json without "confirmed": where the user changed an answer since, the reading may differ by it
  confirmed what answers.json said then; passed: whether the run went on
  slots     every bar by its place, in the order it was counted (playing_order.slots)
  ranges    the ranges of bars kept by number, each with the place of every bar it was written for and the systems they were in then (of); stopped: those the run stopped for
  shown     the systems as fuse.py found them (places.py): how many bars, where the staves are, how they were read
  places    every answer kept by its place, with the systems it was given for; passed_over: those not used that the user has let go,
            also the entries of answers.json in no form that is read (answer_form.py) and the systems that contradict themselves (questions.clashes)

No record means it is not known what was confirmed, which is taken as not confirmed.

Whether an answer still means what it was given for is one rule for all of them, those kept by place and those kept by number (places.py): every bar it is about is looked
for where it stood on the page. Found, the answer goes with them and nothing is asked, also where the numbers are others now; that is said. Else the run stops once. A
record of an older version, which has no bar lines (ranges: no "every"), is compared as it was then: of a range the first and the last bar only, by their names and numbers
and the staves of their systems, and it is said that the record is an older one."""
import hashlib, json, os, re, sys, traceback
import bars as BAR
import answer_form, bar_counts, export, heard, places, playing_order, questions, rules, system_cuts
from jsonio import dump_atomic

FILE = 'kept.json'
AGAIN = ('The "confirmed" in answers.json does not count for this reading. When it is right, also after you changed an answer, '
         'run again with --go, or say so with --answer "yes" (the local model reads that).')


def files(work, fused, voices, answers, unpitched=None, log=True):
    """export.files_to_come, which only tells what changes: where it fails the files are not known (None) and the run goes on. What failed is kept
    in run.log (log: not in a dry run, which writes nothing)"""
    try:
        return export.files_to_come(work, fused, voices, answers, unpitched)
    except Exception as e:
        print(f'Which files will be made could not be worked out ({type(e).__name__}: {e}). The run goes on.', file=sys.stderr)
        if log:
            top = os.path.dirname(os.path.abspath(work))
            with open(os.path.join(top, 'run.log'), 'a') as f:
                f.write('the files to come are not known:\n' + traceback.format_exc())
        return None


def reading(work, pages, answers, unpitched=None, log=True):
    """-> (what the user is shown of the reading, for comparison; the bars by their places)"""
    fused = playing_order.with_rests(BAR.rules(work), answers)
    voices = json.load(open(os.path.join(work, 'voices.json')))
    asked = os.path.join(work, 'questions.json')
    who = lambda r: [r['role'], *(r.get('voices') or []), *([[c['col'], str(c.get('onset') or 0), c['role'], *(c.get('voices') or [])] for c in r.get('changes') or []])]
    systems = {f'page {s["page"]} system {s["system"] + 1}': [s['ncol'], [who(r) for r in v['staves']]] for s, v in zip(fused['systems'], voices['systems'])}
    left = sorted(f'{q["kind"]}: page {q["page"]}' for q in json.load(open(asked)) if not rules.informs(q)) if os.path.exists(asked) else []
    made = files(work, fused, voices, answers, unpitched, log); sounds = made.pop('heard', None) if made else None
    return dict(pages=pages, voices=list(voices['voices']), systems=systems, open=left, files=made, heard=sounds, staves=heard.of_staves(fused['systems'])), playing_order.slots(fused['systems'])


def digest(answers):
    return hashlib.sha256(json.dumps({k: v for k, v in answers.items() if k not in ('confirmed', 'unclear')}, sort_keys=True).encode()).hexdigest()


def unlike(was, now, only_pages=False):
    """how the reading differs from the one confirmed, in words, one line each"""
    out = [f'the pages are {now["pages"]} now, not {was["pages"]}'] if was['pages'] != now['pages'] else []
    if only_pages:
        return out
    if was['voices'] != now['voices']:
        out.append(f'the voices are {", ".join(now["voices"])} now, not {", ".join(was["voices"])}')
    a, b = was['systems'], now['systems']
    for k in [*b, *(x for x in a if x not in b)]:
        if a.get(k) != b.get(k):
            out.append(f'{k}: ' + ('was not there' if k not in a else 'is no longer there' if k not in b else
                                   'its staves are taken otherwise' if a[k][1] != b[k][1] else f'{b[k][0]} bars now, not {a[k][0]}'))
    out += [f'a new question: {q}' for q in sorted(set(now['open']) - set(was['open']))]
    return out


def moved(about, text, at, slots, sure=True):
    """of a record of an older version, in words: the range no longer names the bars it was written for (at: the places of its first and last bar; None: not known). sure: the
    systems at those places are the ones they were, and the numbers are not already counted anew by the answer; else no number is given, for it could be a wrong one"""
    if at is None:
        return f'{about}: bars {text}. It is not known by which count of the bars this was written'
    if not sure:
        return f'{about}: bars {text}. The bars this was written for are not counted by these numbers any more. Please look at the new numbers of the bars and say it again with them'
    now = [slots.index(x) + 1 if x in slots else None for x in at]
    return f'{about}: bars {text}. ' + ('Some of the bars this was written for are not there now' if None in now else
                                        f'The bars this was written for are counted {", ".join(map(str, now))} now')


def check(out_dir, pages, answers, go=False, answered=False, keep=True, unread=(), unpitched=None):
    """May the run go on? go: --go; answered: the user gave an answer in this run. -> (yes or no, what to tell the user where not)"""
    path = os.path.join(out_dir, 'work', FILE)
    was = json.load(open(path)) if os.path.exists(path) else None
    work = os.path.join(out_dir, 'work'); now_there = places.found(work) or {}; there = was or {}
    good = places.numbers_follow(places.follow(answers, there, now_there)[0], there, now_there)[0] if now_there else answers          # by the names and numbers the bars have now
    now, slots = reading(work, pages, good, unpitched, keep); mine = digest(answers)
    # the ranges of bars. Where they no longer fit the run stops once, also with --go; the user has then seen it, and --go lets them stand
    # A range the user wrote anew goes by the list shown last. One that answer.py wrote in this run goes by the count as it is now, the
    # bars of rest of the same answer put in (playing_order.rests_done), as long as the bars read from the pages are the same
    read = lambda at: [x for x in at if not re.search('[<>]', x)]
    list_of = slots if was and answered and read(was['slots']) == read(slots) else was and was['slots']
    named, stop, changed = {}, {}, {}
    for about, text in places.ranges(answers).items():
        old = there.get('ranges', {}).get(about); mine_ = old and old['bars'] == text
        systems_at = lambda at, of: {s: of[s] for s in dict.fromkeys(places.system_of(x) for x in at if x) if s in of}
        at = None if was is None else old['at'] if mine_ else places.bars_at(text, list_of); of = systems_at(at or [], old.get('of', there.get('shown')) or {} if mine_ else there.get('shown') or {})
        put_in = lambda xs: [x for x in xs if re.search('[<>]', x)]
        unseen = bool(was and answered and not mine_ and put_in(was['slots']) != put_in(slots) and list_of is not slots)          # answer.py counted it anew by a list nobody was shown
        if at is not None and places.exact(of) and (old.get('every') if mine_ else not unseen):
            new, why = places.recounted(text, dict(at=at, of=of), now_there, slots); every = True
            why = why and f'{about}: bars {text}. {why[0].upper() + why[1:]}. Please look at the numbers of the bars and say it again with them'
        else:
            at = at if mine_ or at is None else places.bars_at(text, list_of, ends=True); new, every = text, False
            same_there = not of or not places.by_name({}, [x for x in at if x], now_there, of)          # the same name may be another system: one above it was cut, or two were put together
            why = None if at == places.bars_at(text, slots, ends=True) and same_there else moved(about, text, at, slots, same_there and not unseen) + (places.OLD if of else '')
        if why and go and was and about in was['stopped'] and was['slots'] == slots or not why and not every:          # from here on it is for the bars these numbers have now
            at = places.bars_at(text, slots); of = systems_at(at, now_there); new, why, every = text, None, places.exact(of); at = at if every else places.bars_at(text, slots, ends=True)
        if why:
            stop[about] = why
        elif new != text:
            changed[about] = (text, new)
        named[about] = dict(bars=text, at=at, of=of, **(dict(every=True) if every else {}))
    # the answers kept by place. One whose place is not the same is not used, also with --go: the run stops once to say so, and --go goes on
    # without it. Where it is not known which systems it was given for it is used where it can be, and the user is asked to look
    at_place, lost, unknown, out = {}, {}, {}, []
    no_voice = places.no_voice(answers, now['voices'])
    for name, (value, where) in places.entries(answers).items() if now_there else ():
        at = places.given_for(was or {}, name, value, where)
        why = places.misfit(value, where, now_there, at, name) or no_voice.get(name); seen = was and was.get('shown') == now_there and was['reading']['voices'] == now['voices']
        known = why or all(places.system_of(p) in at for p in where)
        if not known and go and seen and name in was['stopped']:
            known, at = True, {s: now_there[s] for s in map(places.system_of, where)}
        if why and not (seen and (name in was.get('passed_over', ()) or go and name in was['stopped'])):
            lost[name] = no_voice.get(name) or places.told(name, value, where, why, at)
        elif not known:
            unknown[name] = places.told(name, value, where, 'it is not known which reading of the pages this was given for', now_there)
        if not why and known and not places.exact(at):          # of an older version, and used: from here on for the systems as they are now
            at = places.given_for(dict(shown=now_there), name, value, where)
        at_place[name] = dict(said=value, at=at)
        out += [name] if why and name not in lost else []
    # what the user said of the systems of a page and the staves found now do not fit: fuse.py left it out
    unfit = places.not_fitting(BAR.rules(os.path.join(out_dir, 'work')))
    for name, text in unfit.items():
        if was and was.get('shown') == now_there and (name in was.get('passed_over', ()) or go and name in was['stopped']):
            out.append(name)
        else:
            lost[name] = text
    # the entries of answers.json in no form that is read (answer_form.split): the run stops once for each as it stands, whatever the pages are
    odd = answer_form.told(unread, json.load(open(os.path.join(out_dir, 'work', 'voices.json'))), now_there, slots) if unread else {}
    past = {k for k in odd if was and (k in was.get('passed_over', ()) or go and k in was['stopped'])}
    out += past; odd = {k: v for k, v in odd.items() if k not in past}
    # the reading. An answer changed since then may have changed the reading: then only the pages are compared
    confirmed = bool(answers.get('confirmed')); same = bool(was) and was['answers'] == mine
    other = unlike(was['reading'], now, only_pages=not same) if was else []
    since = bool(was) and (was['passed'] or answered or not was['confirmed'])         # confirmed since the run last stopped
    right = go or confirmed and since and not other
    # an answer that names some staves of a system and leaves others open, and the system contradicts itself with those as they were taken
    # (questions.clashes): the run stops for it once. Shown, it passes with whatever lets the reading pass
    held = places.without(good, places.no_voice(good, now['voices']))
    clash = questions.clashes(held, json.load(open(os.path.join(out_dir, 'work', 'voices.json'))))
    let = [x for x in clash if was and (x in was.get('passed_over', ()) or right and x in was['stopped'])]
    out += let; clash = [x for x in clash if x not in let]
    yes = right and not (stop or lost or unknown or odd or clash)
    counted = system_cuts.counted_anew(answers, was) if was and not same else set(); sounds = heard.after(answers, was, dict(now, slots=slots), unfit)
    if keep:
        dump_atomic(dict(reading=now, answers=mine, confirmed=confirmed, passed=yes, slots=slots, ranges=named, stopped=sorted([*stop, *lost, *unknown, *odd, *clash]), shown=now_there, places=at_place, cuts=sorted(answers.get('cuts') or []), **(dict(joins=sorted(answers['joins'])) if answers.get('joins') else {}), **(dict(sounds=sounds) if sounds else {}),
                         passed_over=sorted(out)), path, ensure_ascii=False, indent=1)
    said = places.told_of_numbers(changed)
    said += [''] if said else []
    # systems cut in two or put together, or no longer, since the reading was last shown: the staves are named from the start, on other pages too
    said += system_cuts.told_of_names(was['reading'], now, counted) if counted else []
    said += system_cuts.told_of_apart(BAR.rules(os.path.join(out_dir, 'work'))['systems'], system_cuts.counted_anew(answers, was or {}))
    said += [*heard.told(sounds), ''] if sounds else []
    if odd:
        said += ['These entries of answers.json are NOT used, because the program does not read them as they are written:'] + [f'- {x}' for x in odd.values()] + [
            *(['"confirmed" does not cover this: the reading above was made without them.'] if confirmed else []),
            'Answer again where they still hold, or run with --go to go on without them. The file is left as it is.', '']
    if stop:
        said += ['Your answers name these bars by number, and the numbers may not be right any more:'] + [f'- {x}' for x in stop.values()] + [
            'Correct them in answers.json, or leave them if they are right as they stand; then run with --go.', '']
    none = {k: x for k, x in lost.items() if bar_counts.NONE_HAS in x}; lost = {k: x for k, x in lost.items() if k not in none}
    if none:
        said += ['The number of bars you gave is NOT used for these systems:'] + [f'- {x}' for x in none.values()] + [
            'Give another number, take it back ("page 3 system 2 has as many bars as read"), or run with --go to go on without it.', '']
    if lost:
        said += ['These answers of yours are NOT used, because the systems they were given for are not the same now:'] + [f'- {x}' for x in lost.values()] + [
            'Give them again for the systems as they are now, or run with --go to go on without them.', '']
    if unknown:
        said += ['Please check that these answers stand where you meant them:'] + [f'- {x}' for x in unknown.values()] + ['Correct them, or run with --go if they are right.', '']
    if clash:
        said += ['You named some staves of these systems and left others open. With those as they were taken, the system contradicts itself:'] + [f'- {x}' for x in clash] + [
            'Name the staves that are not right, or run with --go if it is right as it stands.', '']
    if confirmed and not right:
        said += (['The reading you confirmed is not the one that is there now:'] + [f'- {x}' for x in other] if other else
                 ['It is not known which reading was confirmed: please look at it once more.'] if was is None else ['This reading is not confirmed yet.']) + [AGAIN, '']
    return yes, said
