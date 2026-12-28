"""What an answer says in the user's own words, read by patterns. The local model turns the answer into settings; what it made is used only
where the pages, systems, bars, times and voices in it are those the user named, each in its own place. Where they are not, the answer counts
as not understood and the user is told so: a wrong setting would go into the files unseen."""
import re

_WORD_NUMBERS = {w: n for words in ('one two three four five six seven eight nine ten eleven twelve', 'first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth')
                 for n, w in enumerate(words.split(), 1)} | dict(top=1, topmost=1)


NAME_HERE = 'NAME'          # what stands for a name in a line that says how to write something; a capital letter stands for a number there
_L = r'(?-i:[A-HJ-Z])(?!\w)'
_LETTER = [re.compile('(?i)' + p) for p in (        # a letter where a number belongs. "staff S" is no such place: it can be the staff of S
    rf'\b(?:pages?|systems?|bars?|measures?|tempo|beat)\s*[ =:]\s*({_L})', rf'\btempo\b[^\n=＝]*[=＝]\s*({_L})', rf'\bstaff\s+(?![SATBM])({_L})', rf'\brepeat\s+({_L})\s*[-–]', rf'\b(?:pages|systems|bars|measures|repeat)\s+\d+[-–+]({_L})',
    rf'(?<=\d)\s*x\s?({_L})', rf'\b(?:is|rest|has)\s+({_L})\s+(?:bars?|staves|staff)\b', r'\b((?-i:N))th\s+time\b', rf'第\s*({_L})\s*(?:頁|個?系統|小節|行|次)')]


def stand_in(line):
    """what a line still holds of how it is to be written, where a name or a number was to be put in: "NAME", "N" ...; None where there is nothing of it"""
    if re.search(rf'(?<!\w){NAME_HERE}(?!\w)', line):
        return NAME_HERE
    return next((m.group(1) for p in _LETTER for m in [p.search(line)] if m), None)


def without_stand_ins(said):
    """the lines of an answer in which every name and number is put in -> ([why the others are not used], the answer without them)"""
    bad, kept = [], []
    for line in said.split('\n'):
        x = stand_in(line)
        if x:
            need = f'has {x} where a name belongs. The line is not used: please write the name in place of {x}' if x == NAME_HERE else \
                f'has the letter {x} where a number is needed. The line is not used: please write the number (of the bar, system, page or beat). Rehearsal letters cannot be looked up yet, so give the bar number'
            bad.append(f'"{line.strip()}" {need}')
        else:
            kept.append(line)
    return bad, '\n'.join(kept)


def number_words(text):
    """every number a text names, in figures or in words (thirteen and more in figures or Chinese only); the top staff is the first"""
    out = {int(x) for x in re.findall(r'\d+', text)} | {n for w, n in _WORD_NUMBERS.items() if re.search(rf'(?i)\b{w}\b', text)} | ({1} if re.search('最上|最頂|最顶', text) else set())
    digit = {c: i for i, c in enumerate('零一二三四五六七八九')} | {'兩': 2, '〇': 0}
    for x in re.findall('[零〇一二兩三四五六七八九十百]+', text):
        n = part = 0
        for c in x:
            if c in '十百':
                n += (part or 1) * (10 if c == '十' else 100); part = 0
            else:
                part = digit[c]
        out.add(n + part)
    return out


_CALLED = [(re.compile(r'(?i)' + p), v) for p, v in (      # what singers are called in an answer -> the voices it may mean
    (r'次女高音|\bmezzos?\b', 'Mz'), (r'(?<!次)女高音|\b(?<!mezzo[- ])sop(?:rano)?s?\b', 'S'), (r'女中音', 'A Mz'), (r'女低音|\baltos?\b', 'A'), (r'男高音|\btenors?\b', 'T'),
    (r'男中音|\bbaritones?\b', 'Bar'), (r'男低音|(?<![男女])低音|\bbass(?:es)?\b', 'B Bar'), (r'(?<![男女])高音', 'S T'), (r'(?<![男女])中音', 'A Mz Bar'))]
_TOGETHER = [(re.compile(r'(?i)' + p), v) for p, v in ((r'男[聲声生]|\b(?:male|men)\b', 'T Bar B'), (r'女[聲声生]|\b(?:female|women|ladies)\b', 'S Mz A'))]
_SUNG = r'女高音|女中音|女低音|男高音|男中音|男低音|sop(?:rano)?s?\b|mezzos?\b|altos?\b|tenors?\b|baritones?\b|bass(?:es)?\b'
_SHORT = re.compile(r'(?<![A-Za-z])(S|A|T|B|Bar|Mz|Ct)\d?(?![A-Za-z])')
_SOLO = re.compile(r'(?i)[獨独]唱|\bsol(?:o|oists?|i)\b')
_NO_SOLO = re.compile(r'(?i)(?:不是|並非|没有|沒有|不)[^，,。；;]{0,6}[獨独]唱|\b(?:not|no|isn.t)\s+(?:an?\s+|the\s+)?(?:\w+\s+)?sol(?:o|oists?|i)\b')
_ONE = r'(?:\d+|[一二兩三四五六七八九十百]+|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b)'
_LIST = rf'{_ONE}(?:\s*(?:[-–~、,，到至和跟與]|\bto\b|\band\b|&)\s*(?:第\s*)?{_ONE})*'
_ORDINAL = r'\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+(?:st|nd|rd|th))'
_ORDINALS = rf'{_ORDINAL}(?:(?:\s*,\s*|\s+(?:and|or)\s+)(?:the\s+)?{_ORDINAL})*'
_PLACES = {k: re.compile('(?i)' + '|'.join(ps)) for k, ps in dict(         # taken out of the text one after the other: what is left is about bars
    page=[rf'(?<![這那每同上下])第?\s*{_LIST}\s*[頁页]', rf'\bp(?:ages?|p)?\.?\s*{_LIST}', rf'{_ORDINALS}\s+pages?\b'],
    system=[rf'第\s*{_LIST}\s*個?\s*[系糸][統统]', rf'{_LIST}\s*[系糸][統统]', rf'(?:\bsystems?|\bsys\.?|(?-i:\bs))\s*{_LIST}', rf'{_ORDINALS}\s+systems?\b'],
    staff=[rf'第\s*{_LIST}\s*[條条]?\s*[行聲譜]', rf'\b(?:staff|staves|lines?|rows?)\s*{_LIST}', rf'{_ORDINALS}\s+(?:staff|staves|lines?|rows?)\b'],
    time=[rf'第?\s*{_LIST}\s*[次遍回](?!女)', rf'{_ORDINALS}\s+times?\b'],
    voice=[r'(?<![A-Za-z])(?-i:S|A|T|B|Bar|Mz)[1-4](?!\d)', rf'(?:第\s*[一二三四\d]\s*部?|\b(?:first|second|third|1st|2nd|3rd))\s*(?:{_SUNG})', rf'(?:{_SUNG})\s*(?:II?|[1-4一二三四])(?![A-Za-z\d\-–~]|\s*(?:[-–~、,，到至和]?\s*\d|[小次遍行起同樣直個]))']).items()}
_ON_REPEAT = re.compile(r'(?i)反[覆復](?:的)?時|\b(?:on|in|with) the repeat\b|\bwhen (?:it is )?repeated\b')        # the second time, without a number
_NOT_THEN = re.compile(r'(?i)不(?:要|用)?唱|休息|空[著掉]|\b(?:not|leaves? out|silent|rests?|tacet|don.t)\b')
_EVERY = re.compile(r'(?i)每|一直|\b(?:every|each|always|all)\b')
_WIDER = re.compile(r'(?i)版面|每|所有|全部|整首|全曲|以後|之後|其他|行的|\b(?:layouts?|every|all|each|throughout|whole|others?|rest)\b')
_INSTEAD = re.compile(r'(?i)[應应][該该]|其[實实]|不是|改[成為]|寫錯|\b(?:not|should|really|actually|instead|rather|wrong)\b')
_LOWEST = r'最[上下底頂顶][面邊边]?那?一?\s*[條条]?[行聲譜]|\b(?:top|bottom|lowest|highest)\s+(?:staff|line|row)\b'


def listed(text):
    """the numbers of a list such as 5, 7 to 9"""
    found = [max(number_words(x) or {0}) for x in re.findall(rf'(?i){_ORDINAL}|{_ONE}', text)]; out = set(found)
    for a, b in re.findall(rf'(?i)({_ONE})\s*(?:[-–~到至]|\bto\b)\s*(?:第\s*)?({_ONE})', text):
        out |= set(range(max(number_words(a)), max(number_words(b))))
    return out


def places(said):
    """the numbers an answer names -> dict(page, system, staff, time, voice, bar), each a set"""
    out = {}; rest = re.sub(rf'(?i)([頁页])\s*([-–~到至])\s*(?=第?\s*{_ONE}\s*[頁页])', r'\2', said)
    for k, p in _PLACES.items():
        out[k] = set().union(*(listed(m.group(0)) for m in p.finditer(rest))); rest = p.sub(' ; ', rest)
    near = re.findall(rf'(?i)({_LIST})\s*小[節节]|\b(?:bars?|measures?)\s*({_LIST})', rest)
    out['bar'] = {int(x) for x in re.findall(r'\d+', rest)} | set().union(*(listed(a or b) for a, b in near))
    if _ON_REPEAT.search(said):
        out['time'].add(2)
    if _NOT_THEN.search(said):          # not the first time is the second, where there are two
        out['time'] |= {3 - n for n in out['time'] & {1, 2}}
    return out


def elsewhere(pages, systems, said):
    """is what a correction holds for (sets of numbers, None for every one) another page or system than the user names?"""
    there = places(said)
    return any(there[k] and (not given <= there[k] if given else not _WIDER.search(said)) for k, given in (('page', pages), ('system', systems)))


def voices_called(text):
    """the voices a text speaks of, by their short names without a number"""
    return set(_SHORT.findall(text)) | {v for p, vs in _CALLED + _TOGETHER if p.search(text) for v in vs.split()}


def speaks_of(name, said):
    """does a text speak of what a staff is called ("S1", "S+A", "piano")? Its number is not looked at"""
    if name == 'piano':
        return bool(re.search(r'(?i)鋼琴|钢琴|伴奏|\bpianos?\b|\bkeyboard\b|\baccompaniment\b', said))
    called = voices_called(said)
    return name.lower() in said.lower() or any(m and m.group(0) in called for v in name.split('+') for m in [re.match('[A-Za-z]+', v)])


def one_for_all(names, said):
    """does a correction give one voice where the user speaks of the men or the women together?"""
    alone = set(_SHORT.findall(said)) | {v for p, vs in _CALLED if p.search(said) for v in vs.split()}
    among = {v for p, vs in _TOGETHER if p.search(said) for v in vs.split()} - alone
    return not any('+' in n or re.search(r'(?i)men\b', n) for n in names) and any(set(_SHORT.findall(n)) & among for n in names)


def solo_lost(names, said):
    """does the user speak of a soloist, and a correction of none?"""
    return bool(_SOLO.search(re.sub(_NO_SOLO, '', said))) and not any(re.search(r'(?i)solo', n) for n in names)


def number_lost(names, said):
    """does the user speak of the first or second of a voice, and a correction of none of those? Where one name is put right by another, one of
    them is enough"""
    asked = [{v + str(n) for v in voices_called(m.group(0)) for n in listed(re.sub(r'(?i)\bII$', '2', re.sub(r'(?i)\bI$', '1', m.group(0))))} for m in _PLACES['voice'].finditer(said)]
    kept = [any(a in re.split(r'[^A-Za-z0-9]+', n) for a in one for n in names) for one in asked]
    return bool(asked) and not (any(kept) if _INSTEAD.search(said) else all(kept))


def other_than_said(names, said):
    """does a correction of who sings say less than the user, or something else?"""
    return one_for_all(names, said) or solo_lost(names, said) or number_lost(names, said)


def as_said(form, said, asked):
    """is a form the model wrote about who sings no other than what the user says, or for the voices and the bars a question?"""
    spoken = voices_called(said); there = places(said); notes = ' '.join(asked)
    pages, systems = ({int(x) for x in re.findall(rf'(?i)\b{k} (\d+)', form)} or None for k in ('page', 'system'))
    bars = {int(x) for ab in re.findall(r'(?i)(?:\bstaff \w+|\bsings) bars? (\d+)(?:-(\d+))?', form) for x in ab if x}
    return ((not spoken or set(_SHORT.findall(form)) <= spoken | voices_called(notes)) and not number_lost([form], said) and not ('staff' in form and solo_lost([form], said)) and not ('every time' in form and not _EVERY.search(said))
            and not (pages and elsewhere(pages, systems, said)) and bars <= there['bar'] | {int(x) for ab in re.findall(r'\bbars? (\d+)(?:-(\d+))?', notes) for x in ab if x})


def every_staff(forms, said):
    """do the forms made of an answer speak of every staff the user numbers? One of two that change places, put right alone, is wrong"""
    return places(said)['staff'] <= {int(x) for f in forms for x in re.findall(r'(?i)\bstaff (\d+)', f)}


def one_row(said):
    """does an answer speak of one staff of one system, by its page, its system and its row?"""
    rows = _PLACES['staff'].findall(said) + re.findall('(?i)' + _LOWEST, said)
    return len(rows) == 1 and bool(re.search(r'(?i)頁|页|\bp(?:age)?\b', said) and re.search(r'(?i)系統|系统|\bsystem\b', said))


_SPEAKS_OF = {k: re.compile('(?i)' + p) for k, p in dict(         # the words by which an answer speaks of a setting (questions.py SETTINGS)
    lyrics_language=r'[語语話话文詞词]|客家|\blanguages?\b|\blyrics\b|\b(?:words|text|sung|sing|pronounced?|pronunciation)\b.*\bin\b',
    hakka_accent=r'[腔調调]|四[縣县]|海[陸陆]|大埔|[饒饶]平|[詔诏]安|\baccent\b|\bdialect\b|\bhakka\b',
    romanise=r'[羅罗][馬马]|拼音|注音|標音|标音|roman|\bpinyin\b|\btransliterat|\bpeh',
    note_names=r'音名|唱名|[簡简][譜谱]|首[調调]|固定|\bdo\b|\bsol-?fa\b|\bsolf|\bnote names?\b|\bletters?\b|\bjianpu\b|\bnumbers?\b|\bnumbered\b',
    tempo=r'速|快|慢|拍|\btemp[oi]s?\b|\bbpm\b|\bfast|\bslow|\bspeed\b|\bbeats?\b|\bper minute\b|[♩=]').items()}


def settings_said(settings, said):
    """the settings the model made of an answer -> (those the answer speaks of, the others): a mezzo is no Hakka"""
    named = lambda k, v: k not in _SPEAKS_OF or _SPEAKS_OF[k].search(said) or len(v) > 2 and v.lower() in said.lower()
    given = {k: str(v).strip() for k, v in (settings or {}).items() if str(v or '').strip()}
    kept = {k: v for k, v in given.items() if named(k, v)}
    return kept, {k: v for k, v in given.items() if k not in kept}
