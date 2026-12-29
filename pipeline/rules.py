"""The rules of fuse.py, readings.py, corrections.py and grace_check.py, registered by name (stage 2B), so that each
can be left out and what it is worth measured (dev/ablate.py), and so that what each one rests on is written down:

    CSA_SKIP_RULES=doubling,undot python pipeline/fuse.py JOB.json --out /tmp/without.json

A rule is registered with
  name        how it is switched off (CSA_SKIP_RULES) and named in the decisions it makes
  why         one sentence that holds for any score
  thresholds  every number it uses: (name, value, what the value is relative to in the document, where it comes from:
              a convention of notation, a measurement, or UNMEASURED: nobody has measured it yet)
  reads       the readings it looks at: audiveris, homr, adopted (the version adopted so far)
  evidence    what else it looks at, of two kinds.
              Where it looks (WHERE): other-staves (the same bar column of its system), other-systems (anywhere),
              neighbour-bars (the adopted versions of the bars next to it on its line, in its system and the systems
              next to it).
              A value decided before it (FIELDS), named as the field of the decisions that set it: clef (the clef
              decided for the staff), length (the length the system decided for the bar's column; a length
              decision about a whole system, with no column, is the system's usual length, from which the vote of
              every column starts, so it bears on the length of any column of that system), unpitched (a bar of
              cross noteheads), extents (where the system's bar lines are), line (the lines of music a staff
              carries, voice-lines'), staff (a staff added to the system, staff-from-engine).
              And: image:<detector>, time-signature, answers, model, voices (the role voices.py gives a staff: a
              sung staff, a keyboard, an instrument), page-text (the words the OCR of the whole page reads under a
              staff, voices.py), lyrics (the lyric text read under a sung staff, lyric_text.py: every text line on a
              page with a text layer, the first line only on a page of pixels).
  makes       the kind of decision it makes: choice, length, layout, pitch, tie, mark, fill, octave; or prompt: it
              decides nothing and records no decision, it lists a bar for review (what counts of it is the items listed)
  departs     (only where it is so) how the code departs from the reason, and why it is left so for now
  off         (only where it is so) why the rule is not in use unless asked for (CSA_USE_RULES=name,name): what was
              measured against it. The code and its tests stay, for when it is mended
  words       (only where it looks for words on the page) every list of words it uses: (name, the words as patterns,
              where they come from). The code takes them from here (words())
  informs     (only a prompt) it puts something to the user's notice that needs no answer: with nothing else to ask there is no
              question, the step ends as one without any (questions.py), a confirmed reading stays confirmed (kept.py), and
              the report says it with its picture (run.py). It is not known to be right, so no answer to copy is given with
              it (questions.py, IN_LETTERS). Without it a prompt asks
  follows     the rules that decide the same thing before it: it decides only where they did not, so that with one
              of them off it decides more (the decisions that then appear under its name are expected)
Where two readings of a bar differ and no rule decides between them (prefer-homr off), the reading that stands is
recorded under no-rule (pipeline/decisions.py): no registered rule, and nothing to switch off; the count of those
bars is the count of disagreements nothing here can settle.
A registration that lacks any of these, or names a kind not listed here, is refused when this module is loaded.
A rule that changes no bar (a prompt: lists none) of any score we can check is a rule to take out."""
import collections, os, re

UNMEASURED = 'UNMEASURED'
OTTAVA_SET = 'set on 001-121 against the 8va lines printed there, each checked on the page (one tuning on one set of scores; to be checked on others)'
DOTS_SET = 'set on 001-121 from how the dots of the repeat signs read there stand (all within 1.8 of the line as read); to be checked on others'
READS = {'audiveris', 'homr', 'adopted'}
WHERE = {'other-staves', 'other-systems', 'neighbour-bars'}         # where else it looks
FIELDS = {'clef', 'length', 'unpitched', 'extents', 'line', 'staff'}          # a value decided before it: the field of those decisions
EVIDENCE = WHERE | FIELDS | {'lyrics', 'page-text', 'time-signature', 'answers', 'model', 'voices'}     # and image:<detector>
MAKES = {'choice', 'length', 'layout', 'pitch', 'tie', 'mark', 'fill', 'octave', 'prompt'}
Rule = collections.namedtuple('Rule', 'name why thresholds reads evidence makes departs follows off words informs')
REGISTRY = {}


def register(name, why, thresholds, reads, evidence, makes, departs=None, follows=(), off=None, words=(), informs=False):
    """enter a rule in the registry; anything missing or unknown is refused"""
    if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', name) or name in REGISTRY:
        raise ValueError(f'rule name {name!r}: empty, malformed or registered twice')
    if not isinstance(why, str) or not why.strip():
        raise ValueError(f'{name}: no reason given')
    if re.search(r'\bp\.? ?\d|\b\d{3}\b', why):
        raise ValueError(f'{name}: the reason names a page or a score; it must hold for any score')
    for t in thresholds:
        if len(t) != 4 or not all(isinstance(x, str) and x.strip() for x in (t[0], t[2], t[3])) or not isinstance(t[1], (int, float)):
            raise ValueError(f'{name}: a threshold needs a name, a number, what it is relative to and where it comes from: {t!r}')
    if not set(reads) <= READS:
        raise ValueError(f'{name}: unknown readings {sorted(set(reads) - READS)}')
    bad = [e for e in evidence if e not in EVIDENCE and not re.fullmatch(r'image:[a-z-]+', e)]
    if bad:
        raise ValueError(f'{name}: unknown evidence {bad}')
    if makes not in MAKES:
        raise ValueError(f'{name}: unknown kind of decision {makes!r}')
    if informs is not False and (informs is not True or makes != 'prompt'):
        raise ValueError(f'{name}: only a prompt can be one that informs')
    if departs is not None and (not isinstance(departs, str) or not departs.strip()):
        raise ValueError(f'{name}: where the code departs from its reason, say how and why')
    if off is not None and (not isinstance(off, str) or not off.strip()):
        raise ValueError(f'{name}: a rule not in use says why')
    for w in words:
        if len(w) != 3 or not all(isinstance(x, str) and x.strip() for x in (w[0], w[2])) or not isinstance(w[1], tuple) or not w[1]:
            raise ValueError(f'{name}: a list of words needs a name, the words and where they come from: {w!r}')
    if not set(follows) <= set(REGISTRY):
        raise ValueError(f'{name}: follows rules not registered before it: {sorted(set(follows) - set(REGISTRY))}')
    REGISTRY[name] = Rule(name, why, tuple(tuple(t) for t in thresholds), tuple(reads), tuple(evidence), makes, departs,
                          tuple(follows), off, tuple(words), informs)


register('staff-from-engine',
         'a staff Audiveris measured where the image detector found none is added',
         thresholds=[('apart', 2.5, 'staff spacing', UNMEASURED)], reads=['audiveris'], evidence=['image:staves'], makes='layout')
register('join-groups',
         'two groups of staves with bar lines at the same places are one system',
         thresholds=[('same_x', 0.6, 'staff spacing', UNMEASURED), ('bar_lines', 3, 'bar lines in a group', UNMEASURED), ('count_apart', 0.5, 'bar lines of the smaller group (at least 1)', UNMEASURED), ('gap', 1.3, 'widest gap between staves inside a system', UNMEASURED)], reads=[], evidence=['image:barlines', 'image:staves'], makes='layout')
register('percussion-system',
         'a one-line staff belongs to the system that a line down the left edge joins it to, or whose bar lines its own '
         'stand at (as two groups of staves are one system); where the two name different systems, or neither names one, '
         'it is read with no system and said; a line inside a five-line staff is no staff of its own',
         thresholds=[('inside', 0.5, 'staff spacing, past the top and the bottom line of a five-line staff',
                      'two detectors measuring one line differ, and a place less than a spacing from a staff is a ledger '
                      'line place of that staff, never another staff: half a spacing is under that bound. Widened after '
                      'the development set was seen (with the lines alone, 5 of 18 such lines were not stopped)')],
         reads=['audiveris'], evidence=['image:systems', 'image:barlines', 'image:staves'], makes='layout',
         departs="the bar lines are compared with join-groups' own numbers (same_x, bar_lines, count_apart) and the left "
                 "edge with the systems detector's; its one number of its own is inside. Nearness is not looked at. With "
                 'the rule off no one-line staff is given to a system: all are said, none is read (not the old way of '
                 'giving each to the system under it). Seen on 6 printings only (169 one-line staves; those that belong '
                 'to the system above nearly all from one source, 083); no printing where the rule should not hold was found')
register('several-lines',
         'one-line staves with another line printed beside them are the lines of a percussion staff of several lines: not read, and said',
         thresholds=[('apart', 1.5, 'staff spacing', 'how far from its line a stroke may stand and still be of the staff (percussion.py, a second voice): '
                      'a line nearer than that shares its strokes. On 001-121 every line of a staff of several has the next one at 1.0, no one-line staff has any')],
         reads=['audiveris'], evidence=['image:staves'], makes='layout',
         departs='how long two lines must run side by side is what the staff detector asks of a staff (staves.link: three strips of the page). '
                 'With the rule off each line is read as a staff of its own. Seen in two printings only (083, 109)')
register('bar-count',
         'engines count the bars of a system differently: three staves of homr, or the image, decide',
         thresholds=[('independent_staves', 3, 'staves of the system that are no keyboard', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['image:barlines', 'other-staves', 'staff'], makes='layout')
register('count-answered',
         'a system has as many bars as the user says it has: it is taken from a reading that has that number itself, one of Audiveris before homr; where there is none, it is cut at the lines counted in the '
         'image, and where these are not as many either nothing changes and the run stops to say so. Which reading a page is taken from is settled before, without the answer, so no system the user did not speak of changes. (Measured by hand on the 17 systems of '
         '11 development scores whose bars had been counted wrong: 74 bars of voices went from wrong to right and 4 from right to wrong; 4 of the 17 systems and 50 of the 74 are in one score. That a reading '
         'which has the number itself goes first was settled after a first measurement on the same bars had given 74 and 10, so this is the weaker evidence)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['answers', 'image:barlines'], makes='layout', follows=['bar-count'])
register('answer-same-bar',
         'an answer is for the bars it was given for: each of them is looked for where it stood on the page, all its staves and both its bar lines, and the answer goes with it, whatever its number is '
         'now; where one is not found, or one stands between them that was not there, the run stops once and gives no number',
         thresholds=[('near', 2, 'spaces between staff lines, for a bar line across the page and a staff up and down', 'measured on the development scores: in 25 folders whose pages were read twice (380 systems) '
                      'no bar line stood more than 0.37 from where it had been and no staff more than 0.64; the narrowest bar is 7.5 wide. To be measured again if a page read twice ever differs by more than 1. Where a page is made into a picture of another size about 2 percent of the systems '
                      'have another number of bar lines (5 of 216, seen in the picture alone, not by the whole program): what is said of those bars stops too')],
         reads=[], evidence=['answers', 'image:staves', 'image:barlines', 'extents'], makes='layout',
         departs='a whole system is known by its staves alone. A record of an older version has no bar lines, and with the rule off none are looked at: then the names, the numbers and the staves are compared, '
                 'and of a range only its first and its last bar')
register('cut-answered',
         'a system the user says is two is cut at the staff they name; nothing is cut without an answer. (Measured by hand on the 2 systems of 2 development scores that were two read as one, 59 bars of '
         'voices: notes and lengths went from wrong to right in 15 bars and from right to wrong in none; with the name of the voice and one bar after the other 30 and 4, these 4 by a name written '
         'wrongly in the answers it was held against. Two scores are few. The names on later pages can change with it: the run shows where)',
         thresholds=[], reads=[], evidence=['answers', 'image:staves'], makes='layout', follows=['join-groups'])
register('bar-order',
         "Audiveris's bars of a system, where they do not run one after the other (a bar ends before it starts, or the next starts inside it), are no reading of its bar lines",
         thresholds=[('overlap', 2, 'staff spacing two neighbouring bars may share (the bar line between them)', 'measured on 001-121: Audiveris bars share up to 1.5; the one system whose bars ran into each other, 17.6 to 21.3')],
         reads=['audiveris'], evidence=['staff'], makes='layout')
register('image-bar-lines',
         "homr's bars are cut at the bar lines measured in the image when it shows as many",
         thresholds=[], reads=['audiveris', 'homr'], evidence=['image:barlines', 'staff'], makes='layout')
register('bar-line-gap',
         "homr's bars, where the image shows more or fewer bar lines than homr's count: each bar line goes onto the one image bar line standing between the notes of the two bars, if there is exactly one",
         thresholds=[], reads=['homr'], evidence=['image:barlines', 'staff'], makes='layout')
register('first-column',
         "the first bar of a system begins at the system's left edge where homr reads a note between that edge and the start of Audiveris's first bar",
         thresholds=[], reads=['homr'], evidence=['image:staves'], makes='layout',
         departs="where Audiveris took several bars at the head of the system for one, the first bar becomes as wide as all of them; it held none of "
                 "their notes before, so it is left so until the count of bars is settled (seen once on the development scores, on a page taken from the other reading). UNVERIFIED: on scores "
                 "not seen before it changed one bar, wrong before and after; no harm and no evidence")
register('repeat-sign',
         "a bar holding only the sign 'repeat the bar before' plays the bar before it (the sign as the image shows it, "
         "or as Audiveris read it; off: neither)",
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['image:repeat-sign', 'length', 'neighbour-bars', 'unpitched', 'extents', 'line'], makes='fill')
register('usual-carried',
         'a system in which no two bars have the same length has the usual length of the system before',
         thresholds=[('same_length', 2, 'bars of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-systems'], makes='length')
register('both-read-length',
         'a bar has the length both engines read a part with, where neither the usual length nor the counted one is read so',
         thresholds=[('parts', 2, 'parts of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='length')
register('cut-to-metre',
         'a bar Audiveris alone shows at the usual length, where homr reads three parts longer, has the length homr reads',
         thresholds=[('long', 3, 'usual bar length of the system', UNMEASURED), ('homr_parts', 3, 'parts of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-staves', 'time-signature', 'length'], makes='length', follows=['both-read-length'])
register('single-reading-length',
         'a length unlike the usual one that one engine shows in one part only, with no time signature for it, gives way to the usual length. The time signature is the one Audiveris read or the one homr writes. '
         'homr\'s is not read on the page: its upper number is the middle one of the lengths of homr\'s own bars around it, so it says how long homr mostly reads the bars there. It is kept as evidence: '
         'without it, on the development pieces, this rule set 2 wrong bars of the system right and 20 right ones wrong, and 2 were wrong either way (looked up on the pages by one person)',
         thresholds=[('parts', 2, 'parts of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-staves', 'time-signature', 'length'], makes='length', follows=['both-read-length', 'cut-to-metre'])
register('keyboard-no-cross',
         'the staves of a keyboard are not looked at for cross noteheads',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['image:cross-heads'], makes='mark')
register('cross-heads',
         "a bar whose noteheads are crosses (half its notes or more, two at least) is sounded without pitch; a bar with "
         "too few notes to judge goes with the bar before it; not on a keyboard's staves, whose chords stack heads that "
         "the image test now and then takes for crosses (keyboard-no-cross) (off: no bar is taken for one without pitch)",
         thresholds=[('heads', 2, 'cross noteheads in the bar', UNMEASURED), ('share', 0.5, 'notes of the bar', UNMEASURED),
                     ('notes', 2, 'notes of the bar to judge by', UNMEASURED)],
         reads=['homr'], evidence=['image:cross-heads', 'neighbour-bars'], makes='mark',
         follows=['keyboard-no-cross'])
register('usual-length',
         "the system's usual bar length holds wherever two staves show it",
         thresholds=[('staves', 2, 'staves of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='length')
register('read-again',
         'where notes of a bar as it is taken end after the end of the bar, homr reads that system once more, cut out of the page (reread.py). The lengths '
         'of the notes are taken from that reading in this bar alone, and only where it fills the bar exactly and has the same notes in the same order; the bar stays on the '
         'review list, which says so. Nothing else of that reading is used: in bars both engines had read alike it broke about one in a hundred, so it is no '
         'reading to put in the place of a whole system. '
         'The two are compared after the corrections that move a note by an octave (8va, the clef of a tenor) or give it an accidental (key, tie); the second reading '
         'has none of these, so a bar they touched does not match and stays as it was: 4 bars of 3 development scores. '
         '(The three conditions were set down before the measurement. In two groups of the development scores, as run: 26 bars and 27 were made right, no right one wrong, 8 and 5 '
         'stayed wrong, 2 could not be told; enlarging the cut made no more right. The cost: half of the systems are read in 4 seconds, the longest took 10, and 19 in the measurement before. '
         'On scores kept out of the development the group is too small to tell: 14 bars of 9 scores were changed, 12 made right, no right one wrong, 2 stayed wrong, and the '
         'criterion asks for 15 bars; not one place there became worse, and nothing else changed. A score took 32 seconds more there (median), 2 minutes 39 at most. '
         'A system that is not read in the time given, or on which homr fails, keeps what it has, and the report says so: a failure was seen on 2 systems of the development '
         'scores, the time running out only in the tests)',
         thresholds=[('margin', 8, 'staff spacings of the page kept above and below the system, up to the middle to its neighbour', 'as measured with; no other was tried'),
                     ('timeout', 120, 'seconds', 'six times the longest seen, 19'),
                     ('late', 2, 'systems of a piece that took longer than that: the others are not tried', UNMEASURED)],
         reads=['homr', 'adopted'], evidence=['length'], makes='length')
register('homr-silent',
         'a bar homr left empty is no reading of homr, not a reading of silence (the bar stays unsure)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=[], makes='fill')
register('undot',
         'a homr bar that overfills by the dots the image does not show is read without them',
         thresholds=[], reads=['homr'], evidence=['image:dots', 'length'], makes='length')
register('tenor-octave',
         'a tenor on a treble staff sounds an octave lower, whether or not the 8 was read',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-staves', 'clef', 'other-systems'], makes='octave')
register('octave-vote',
         "a voice on treble staves sounds in the octave Audiveris read for it on most of its staves (an octave clef it "
         "read there), and every staff of it is brought to that octave (off: each staff as read)",
         thresholds=[], reads=['audiveris'], evidence=['other-systems', 'clef'], makes='octave', follows=['tenor-octave'])
register('octave-clef-image',
         'a voice whose staves nearly all show an 8 hanging under the treble clef sounds an octave lower',
         thresholds=[('staves', 3, 'staves of the voice', UNMEASURED), ('seen', 0.8, "share of the voice's staves", UNMEASURED)], reads=['audiveris'], evidence=['image:octave-clef', 'clef'], makes='octave', follows=['tenor-octave', 'octave-vote'])
register('octave-answered', 'a staff on a treble clef sounds an octave lower, or as written, where the user says so: this goes before every other rule about its octave',
         thresholds=[], reads=[], evidence=['answers'], makes='octave', departs=None)
register('octave-clef-ask',
         'the user is asked whether an 8 is printed under a treble clef that sounds as written, for voices that are no tenor: where the image shows one on nearly all staves of these voices, or on a '
         'staff where Audiveris read one too. Nothing is changed. (On the development scores 2 questions, and for both the 8 is printed; measured on the pages before they were straightened there was a third, where the image took another mark for it. '
         'That is why it is asked and not done. With both sources on one staff none of the staves looked at was wrong, but only one of them is of a voice that is no tenor. On scores kept apart for testing the questions that came up, and what came of copying their lines, were right; there were few. The lines given to be copied: 10 on 2 development scores, all right, so 2 scores are all that speaks for it)',
         thresholds=[('staves', 3, 'staves of the voices', UNMEASURED), ('seen', 0.8, 'share of these staves', UNMEASURED)], reads=['audiveris'], evidence=['image:octave-clef', 'clef'], makes='prompt',
         follows=['octave-clef-image'])
register('clef-vote',
         'engines name different clefs: the clef the staff has in the other systems decides',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-systems'], makes='pitch')
register('clef-other-systems',
         'a bass or C clef on one staff of a voice that has a treble clef on most of its staves is a misread treble clef where homr read the first note of that staff and more than half of them as in a '
         'treble clef (the rests where it has no note); the staff then has the octave of its voice like the others. A voice that really changes to a bass clef is left: homr reads its notes in that clef. '
         '(On the development scores 7 staves of 4 scores, two of which are the same piece, so 3 that tell on their own: all 7 are treble clefs on the page. On the 9 staves where the clef '
         'does change homr read no note at all in a treble clef, on the 7 at least 9 of 10. The condition was set after these had been seen, and loosened from every note and rest to the first note and more than half '
         'of the notes, for stray marks in another clef; so these scores are no independent check of it. On scores kept apart for testing no staff of this kind came up: there is no independent evidence. '
         'Where a clef changed by this rule is ever found wrong on a page, the rule is switched off and measured again)',
         thresholds=[('most', 0.5, "share of homr's notes of the staff: more than this", UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-systems', 'clef'], makes='pitch', follows=['clef-vote'])
register('second-reading',
         'a second Audiveris reading (straightened, cross heads) gives the bars it reads on better evidence; the doubling rule is no evidence in that choice, and a length counts only where both readings give the bar the same length',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['length', 'unpitched', 'clef', 'other-systems', 'image:cross-heads'], makes='choice')
register('length',
         'the one reading that fills the bar stands',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='choice')
register('rest-or-notes',
         'neither fills the bar: a whole-bar rest stands against notes that do not add up',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='choice', follows=['length'])
register('doubling',
         "the reading with more notes of its own that another staff has at the same moment stands; Audiveris's only if another staff has every one of them",
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='choice', follows=['length', 'rest-or-notes'])
register('fermata-homr',
         "where the engines agree on the notes and Audiveris's reading was taken, a fermata homr read there is kept (then the vote of the "
         'staves: fermata-vote); on the development scores it adds 83, of which 80 are printed',
         thresholds=[], reads=['homr', 'adopted'], evidence=[], makes='mark')
register('fermata-vote',
         'a fermata fewer than half the staves show is dropped',
         thresholds=[('share', 0.5, 'staves of the system with a reading', UNMEASURED)], reads=['adopted'], evidence=['other-staves'], makes='mark')
register('silent-bar',
         'a bar of rests only is one rest of the whole bar',
         thresholds=[], reads=['adopted'], evidence=['length'], makes='fill')
register('tie-union',
         'where both engines read the same notes, a tie either saw is kept (the same notes: onset, length, letter and octave; the accidental is not compared, system-key and tied-pitch settle it, and tied-pitch needs the tie first)',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['unpitched'], makes='tie')
register('slur-new-word',
         'a tie leading to a note with a new word under it is a slur; a word is taken only where two readings agree: a word the OCR of the whole page begins (page-text) where the lyric text read under a sung staff has a syllable with a letter (lyrics), from syllable_before before the syllable to syllable_after after its end; a tie both engines read is kept whatever the words are',
         thresholds=[('centre', 0.5, 'staff spacing', UNMEASURED), ('before', 1.5, 'staff spacing', UNMEASURED), ('after', 2.5, 'staff spacing', UNMEASURED),
                     ('syllable_before', 1.0, 'staff spacing', UNMEASURED + ': set by hand, not tuned'),
                     ('syllable_after', 0.5, 'staff spacing', UNMEASURED + ': set by hand, not tuned')],
         reads=['audiveris', 'homr', 'adopted'], evidence=['page-text', 'lyrics', 'voices', 'length', 'neighbour-bars', 'unpitched'], makes='tie')
LIKE_WORDS = 'the number of slur-new-word, taken over as it is'
register('tie-no-curve',
         'on a sung line a tie that only Audiveris read, where the page shows no curve arriving at the second note and the ink of a word begins under that note, is none: '
         'the note is sung again. Where either cannot be told, or the two notes have no place on the page, the tie stays. The words are found by their ink, so it holds for any '
         'script',
         thresholds=[('centre', 0.5, 'staff spacing', LIKE_WORDS), ('before', 1.5, 'staff spacing', LIKE_WORDS), ('after', 2.5, 'staff spacing', LIKE_WORDS),
                     ('gap', 0.35, 'staff spacing without ink that parts two words', 'the number that parts two text lines, used across the line; not tuned'),
                     ('low', 8 / 9, 'staff spacing: a first text line lower than this is passed over', 'the first percentile of the heights of 2,291 lines that '
                      'the text layer of the page gives words for; written down before the heights were measured')],
         reads=['audiveris', 'homr', 'adopted'], evidence=['image:tie-arrives', 'image:words-under', 'voices', 'length', 'neighbour-bars'], makes='tie',
         departs='it drops some ties that are printed: notes on ledger lines are taken for words, and a curve a line cuts is not seen. Of 561 such ties of the '
                 'development scores, each judged on the page, it drops 106 of 145 false ones and 10 of 415 true ones. The condition was set after those scores had been seen, on one '
                 'half of them, and tried on the other half as a second attempt (another condition had failed there). On scores not seen before, judged blind, it dropped 56 '
                 'false ones and 2 true ones. These are what the rule decides. In the output of the development scores 104 false and 3 true ones are gone: chord-tie, which comes '
                'after it, ties 9 again (2 false, 7 true), each a note of a chord whose other notes are tied to the same chord')
register('chord-tie',
         'a chord tied in part to the same chord is tied whole',
         thresholds=[], reads=['adopted'], evidence=['length', 'neighbour-bars'], makes='tie')
register('page-tie',
         'a curve arriving at the first note of a page from the same pitch before it is a tie',
         thresholds=[], reads=['homr', 'adopted'], evidence=['image:tie-arrives', 'length', 'neighbour-bars', 'unpitched', 'extents', 'line'], makes='tie')
register('voice-lines',
         'what reaches over a line break follows the voice, not the position of the staff (off: by position)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-systems', 'clef'], makes='layout')
register('ottava',
         'notes under an 8va mark the image shows sound an octave higher (lower for a mark below the staff), from the 8 to the end of its dashed line; a mark on a sung staff is not taken (voices: an 8 above or below one is a word or a dynamic)',
         thresholds=[('head', 0.5, 'staff spacing: half a notehead, either side of the span of the mark and its line', OTTAVA_SET)],
         reads=['homr', 'adopted'], evidence=['image:ottava', 'unpitched', 'extents', 'voices'], makes='octave')
register('line-tie',
         'a tie over a line break inside a page is found as one over a page break is (off: page breaks only)',
         thresholds=[], reads=['homr', 'adopted'], evidence=['image:tie-arrives', 'length', 'neighbour-bars', 'unpitched', 'extents', 'line'], makes='tie')
register('fermata-image',
         'a fermata the image shows and no engine read is set, also one over a bar line',
         thresholds=[('on_bar_line', 0.8, 'staff spacing', UNMEASURED), ('to_note', 1.5, 'staff spacing', UNMEASURED)], reads=['homr', 'adopted'], evidence=['image:fermata', 'extents'], makes='mark')
register('fermata-alone',
         'a bar whose fermatas, on all its staves, were all read by Audiveris alone (homr read none at these moments, the image shows none by its shape) is not held. '
         '(On the development scores 44 bars in 28 scores, each looked at on the page by one person: no fermata is printed over 34 of them, one is over 10. The cut was thought of after a sample had been looked at, '
         '24 of these bars, 20 of them without a fermata; the way to measure it was then locked anew and the bars not yet seen were looked at: 14 of 20 without. The 10 that are printed are lost with it unless the user says so. '
         'What homr alone read stays: over 20 of 25 such bars one is printed. On the scores held back from development the rule holds as well)',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['other-staves', 'image:fermata'], makes='mark', follows=['fermata-homr', 'fermata-vote', 'fermata-image'])
register('fermata-alone-told',
         'the bars fermata-alone does not hold are pointed out with their staves and beats, and how to say that a fermata is printed there. Which of them are printed is not known, so no line to copy is given',
         thresholds=[], reads=['adopted'], evidence=['answers', 'voices'], makes='prompt', follows=['fermata-alone'], informs=True)
register('fermata-answered',
         'a bar has the fermatas the user says it has, or none: on the notes and rests that begin on the beat named, of all staves or of the voices named, or on the one note named. '
         'Where a fermata was read at that moment on these staves, it goes back on what it was read on, and on nothing else that begins there',
         thresholds=[], reads=['adopted'], evidence=['answers'], makes='mark', follows=['fermata-alone'])
register('fermata-whole-rest',
         'over a rest of the whole bar a fermata is printed in the middle of the bar and says no beat: where another staff has a fermata later in the bar, the bar is held from the first of those on, not from its beginning. '
         'Where only such rests have one, the whole bar is held as before, and so it is where the user said it of that staff. '
         '(On the development scores 13 bars in 11 scores were held too early by half a beat to three and a half; looked at on the page by one person, the other fermata is printed where it was read in all 13)',
         thresholds=[], reads=['adopted'], evidence=['other-staves'], makes='mark', follows=['fermata-alone', 'fermata-answered'])
register('fermata-every-step',
         'a fermata slows the files from its beginning to its end: where the tempo changes on the way, as at each step of a ritardando, the new tempo is slowed too, and after the fermata the tempo is the one the score has there. '
         'Before, the first change ended it. (On the development scores 36 bars in 25 pieces of music, about one in eight of those that are held; all 36 were looked at on the page by one person: a fermata is printed over every one, '
         'over the notes or rests from which the files are slow; one is held a beat too long, by a sign the image shows that belongs to the staff below. On the scores held back from development there were too few such places to tell; none of them went further from the page)',
         thresholds=[], reads=['adopted'], evidence=['page-text'], makes='mark', follows=['fermata-whole-rest'])
register('fermata-end-together',
         'of several fermatas in a bar that end at the same moment, over notes or rests that begin at different ones, the files are slow from the last to begin: all stop together there, and a longer note beside it is only held on. '
         'Fermatas that end at different moments stay as they are, and so does one the user says is over a rest of the whole bar. (68 bars in 40 development scores have such fermatas, all looked at on the page by one person: in every one both the longest and the last to begin are printed and end together. '
         'The files change in 55 of them; in 9 of the others a short note beside the long one was given the sign too, and the bar is still slow from there. On the scores held back from development there were too few such places to tell; none of them went further from the page)',
         thresholds=[], reads=['adopted'], evidence=['other-staves'], makes='mark', follows=['fermata-whole-rest', 'fermata-answered'])
register('repeat-other-side',
         'a bar line an engine read as a repeat sign on one side, with dots on its other side in the image, is a repeat sign on both',
         thresholds=[('staves', 0.25, 'staves of the system that show the dots (two at least, where there are two)', UNMEASURED)],
         reads=['audiveris', 'homr'], evidence=['image:repeat-dots', 'extents'], makes='mark')
register('repeat-end-unseen',
         'the end of a repeat that one engine alone reads, with the dots of the sign beside the line found in no staff of the image, is played as read and is put to the user. '
         'It only asks: not to play such an end was tried, and took away true ones. On the development pieces with a page record 42 true ends all showed dots in one staff at least and '
         '3 false ones in none (1 of the 3 had enough votes to be played, and the rule was thought of after it was seen). On the pieces held back, of 18 ends with enough votes, '
         '5 showed dots in no staff and all 5 were true; in 2 pieces a true repeat was no longer played. So dots not found do not say that none are printed. How many staves '
         'read the end does not tell the two apart either. The line that takes the end out is not given to be copied: the two bars are named and the user puts them in. Starts are left alone: at the beginning of a line the dots stand behind the clef, where they are not looked for',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['image:repeat-dots', 'extents'], makes='prompt')
register('grace-both',
         'a grace note stands only where both engines read one before the same note',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=[], makes='mark')
register('rest-length',
         'a bar in which every part rests, in a system that shows no length, is as long as the bars of the system before, or else as its time signature says, or else as its whole rests. The time signature is the one Audiveris read; '
         'only without one is it the one homr writes, which is worked out from the lengths of homr\'s own bars and not read on the page. (The order is a matter of principle. On the development pieces it changed '
         '2 of the 21 such bars with a signature Audiveris read, both from wrong to right; they are one passage printed in two scores, so one example. No evidence apart from the development scores: '
         'the scores held back have too few places to tell. Should a page show, once, that a signature read made a right length wrong, the order goes back to what it was)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-systems', 'time-signature', 'length'], makes='length')
register('breve',
         'a whole note homr reads alone in a bar twice as long is a breve (homr knows no longer note than the whole note)',
         thresholds=[('whole', 4, 'quarters', 'convention: homr has no note longer than a whole note'), ('bar', 8, 'quarters', 'convention: a breve is two whole notes')], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='length')
register('breve-answered',
         'a bar is as long as the user says, any length from half a quarter to sixteen, on all staves of its system, and the reading of every staff is chosen by that length (breves.py). '
         'Four quarters is a length like the others: it no longer only says that the bar is not to be asked about again. In a bar said to be eight quarters long, a whole note homr reads alone from the start of the bar on a staff where Audiveris reads no note is a breve, '
         'also where no other staff fills the bar (breve): the answer is the evidence. Without an answer nothing changes. '
         'homr reads a long (the same head with a stem) as a whole note too, and it is made eight quarters long like a breve: not sure to be right. A long was twice a breve, and at the end of a piece it '
         'mostly means a note held at will; the bar holds what the user says, and this program does not tell the two signs apart (3 such bars in 2 development scores). Where the local model puts an answer into the written form, a number of beats is '
         'taken only if the words of the user hold it, but four and eight are always taken: they are the two answers to the question about double whole notes, which may be given without a number. '
         '(Tried on 58 bars of the development scores whose length was wrong, a page record made by one person: with the answer all 58 had the right length, 37 of them every note right too, and 21 still a wrong note). '
         'The reading chosen by the length may lack a tie the other one had: a note held into the next bar then begins anew there, and the reply says so (looked up on the page by one person '
         'who had seen the output before: 2 of 21 notes elsewhere that such an answer changed, both in one score; 15 of the 21 became right, and 4, in one other score, went further from the page: the bar they are in is misread, '
         'and a note of the bar before, that no longer sounds into it, had hidden that by chance)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['answers', 'length'], makes='length', follows=['breve'])
register('given-length-ends',
         'in a bar whose length the user gave no note sounds past the end of the bar: that length is sure, so a note read longer is read too long. It is cut at the end of the bar and keeps its tie, one that begins behind '
         'the end is left out, and both are told in the reply and in the report. Where the notes do not fill that length, the tie of a note that ends before the end of the bar leads nowhere: the note ends where it is written '
         'and stays in the lines (tied-note-no-line would leave all of a long note out of them), and the reply says how far it sounds. '
         'The note it was held into in the next bar is then struck once more. Where the length given is that of the page, most notes elsewhere that change with it become right; two of 21 looked up in the development scores were such a note struck again. '
         'Left as they were they sounded into the bar behind and stood there as notes together that are none: of ten bars given another length to try it, '
         'three made a voice divide that does not',
         thresholds=[], reads=['adopted'], evidence=['answers', 'length'], makes='length', follows=['breve-answered'])
register('lines-as-read',
         'into how many lines a voice divides is judged by all of the piece, and is judged by the piece as read, so that no file comes or goes with an answer about single bars. '
         'Answers about single bars (the count stays): how long a bar is, a note written by hand, lines that cross, bars of rest put in, bars left out, the order the bars are played in (repeats, jumps, endings, only the nth time). '
         'Answers about what a voice is (the count is made anew, for the voice holds other music then): who sings a staff, for all of a system or from a bar on, systems that are one, the octave of a staff, what is without pitch, the names. '
         'A note written by hand goes to a line that is free at that moment; where there is none the notes read there stay in the lines, the written one is in the file of the voice alone, and the reply and the report say so. '
         'There is no way yet to say that a voice divides from a bar on',
         thresholds=[], reads=['adopted'], evidence=['answers', 'voices'], makes='mark')
register('breve-asked',
         'a bar taken to be four quarters long in which a staff of two notes or more fills eight, while homr reads one whole note or rest alone on every other staff that holds anything and Audiveris '
         'no note there: double whole notes may be printed (breve). The user is asked once for the piece; without an answer the bar stays as it is, and one the user says is four quarters long stays so and is not asked about again '
         '(33 bars, all in one score and all right; the condition was chosen after the bars had been seen, so that is no test)',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['other-staves', 'length', 'answers'], makes='prompt')
register('breve-alone',
         'a bar taken to be four quarters long under a time signature of eight, in which every staff with notes was read as one whole note alone: double whole notes may be printed on all of them. It is listed in the '
         'question of breve-asked for the user to look at on the page, and is in no line to copy; without an answer it stays as it is, and one the user says is four quarters long is not listed again '
         '(17 bars in 4 scores, 16 of them right and 1 wrong: there whole notes are printed; the condition was chosen after the bars had been seen, so that is no test)',
         thresholds=[], reads=['adopted'], evidence=['time-signature', 'length', 'answers'], makes='prompt', follows=['breve-asked'])
register('grace-seen',
         'on a sung staff, a grace note homr read stands where the local model sees one in the picture; of those it saw in the development scores one in forty (four places in four scores) is not printed on the page',
         thresholds=[], reads=['homr', 'adopted'], evidence=['model', 'unpitched'], makes='mark')
register('tie-over-grace',
         'a line from a note to the next of its pitch is no tie where a grace note stands before that next one: another note of the voice lies between the two (thought of after one such place, the only one among the grace notes the model saw in the development scores: no measure of how often it is right)',
         thresholds=[], reads=['adopted'], evidence=['neighbour-bars', 'line'], makes='tie')
register('system-key',
         "the staves of a system have one key, the one most of the keys the two engines read at the start of each staff show; where none has most, homr's, as a preference measured where the two engines read a key differently, and marked for the user; a staff that is no sung staff and that both engines read in another key in many of its systems is a transposing instrument and keeps its own; a key that changes inside a system is decided bar column by bar column the same way, from the first column that decides the key the last one decides, where the next system opens in it; a staff read with fewer signs than the key in force takes them where the other engine read the note with the sign",
         thresholds=[('votes', 3, 'key readings of the system (two a staff)', 'set on 001-121 against the keys printed there (one tuning on one set of scores; to be checked on others)'),
                     ('majority', 0.5, 'key readings of the system', 'set on 001-121 against the keys printed there (one tuning on one set of scores; to be checked on others)'),
                     ('apart', 0.5, 'systems the staff has (a staff both engines read in another key this often is left alone)', UNMEASURED)],
         reads=['audiveris', 'homr', 'adopted'], evidence=['other-staves', 'voices'], makes='pitch')
register('tied-pitch',
         'a note a tie leads to over a bar line keeps the accidental of the note it comes from',
         thresholds=[], reads=['adopted'], evidence=['length', 'neighbour-bars', 'line'], makes='pitch')
register('prefer-homr',
         "where no rule decides between two readings of a bar, homr's stands (off: Audiveris' stands)",
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='choice', follows=['length', 'rest-or-notes', 'doubling'])
register('cut-short',
         'where the length of the bar chose the shorter of two readings and the longer one holds all its notes and goes on '
         'after its end, notes may be missing from the output: the bar is listed for review',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length', 'neighbour-bars', 'line'], makes='prompt')
register('past-end',
         'where a note of a voice ends after the end of its bar (export.past_end), the length of the bar and the notes kept do '
         'not go together: the bar is listed for review',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='prompt')
register('not-filled',
         'where the engines agree on a bar or a rule decided it, and the notes and rests kept do not end where the bar ends, the length '
         'or a note is likely wrong: the bar is listed for review, those last where the other staff of the same instrument fills the bar '
         '(of 40 such bars of the development scores 31 were wrong; on keyboards 14 of 21, the right ones being lines that go over to the other staff)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length', 'voices'], makes='prompt', follows=['past-end', 'cut-short'])
register('drum-rest',
         'a bar of a percussion staff that only one engine read, and read as silent, is listed for review '
         '(UNVERIFIED: of 25 such bars of the development scores 9 had something printed, all of them in one score; on other staves 2 of 36; '
         'no such bar in the scores not seen before: no harm and no evidence)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['clef'], makes='prompt')
register('length-other',
         'where a page was read twice by Audiveris and the two fusions take a bar to be of different lengths, the bar is listed for review '
         '(weak evidence: of 23 such bars of the development scores 8 had a wrong length, two fewer would be under the share of the '
         'reason prior; the length not taken was right in 6 of the 8, but wrong in all of the other 15, so nothing is changed by it)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='prompt')
register('reading-gap',
         "where a bar's length chose the reading taken and that reading has a time in it that no note and no rest of any voice covers, "
         'the bar is listed for review; the reading is not changed (of 30 such bars of the development scores 16 were wrong, of 30 '
         'without a gap 3; the other reading was right in 5 of the 16; judged without knowing which were listed, on scores not seen before '
         '17 of 26 were wrong, of 26 bars not listed 5). It is a prompt for accompaniments: 84 of the 86 bars of the '
         'development scores are on keyboards, 75 of them with notes of the other staff in the gap, about half of those wrong; '
         'of voices it says almost nothing new, and it stands after the reasons they are listed for. Those where the other staff of the same instrument has notes '
         'there come last (UNVERIFIED: that they are right more often was seen in the same sample, 13 of 26, and not measured on others)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length', 'voices'], makes='prompt', follows=['not-filled', 'length-other'])
register('other-reading',
         'where a page was fused twice, a bar one fusion could not settle and the other did, with other notes, is listed for review '
         '(judged without knowing which were listed: on scores not seen before 15 of 30 such bars were wrong, of 30 bars not listed 1; '
         'on the development scores 12 of 30, 3 of them in the score that gave the idea; the notes of the other fusion were right in 3 of the 12)',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=[], makes='prompt', follows=['cut-short', 'past-end', 'not-filled', 'length-other'])
register('order-bound',
         'the order the bars are played in is worked out in a bounded number of steps: between two moves to another bar every step is at a '
         'later bar, a repeat sign sends back one time less than it is played (anew at most once for each jump), and a jump moves once and once more '
         'to its coda; so bars x ((jumps + 1) x repeats taken + 2 x jumps + 1) steps are enough for any piece and any answer. An order that needs '
         'more goes round in a circle: it is stopped there and said. No reading of a page changes it, and it cannot be switched off',
         thresholds=[('steps', 1, 'the most steps the bars, their repeats and the jumps of the answer can need',
                      'an upper bound derived from the input, not measured')], reads=['adopted'], evidence=['answers'], makes='prompt')
register('first-ending',
         'the bars from a bracket numbered 1 to the sign that ends the repeat are its first ending, left out the last time; the bracket nearest to the '
         'sign counts. A first ending never begins where the repeat begins: nothing would be left to be repeated, so a 1 read there is none. A bracket holds for the '
         'whole system, over whichever staff it was read, a one-line staff of percussion too: on the development scores one piece (and its copy) has brackets '
         'there, a first and a second ending, and both are printed; none was read there that is not. No evidence apart from the development scores: the scores held back have too few '
         'places to tell. Should a bracket taken from another staff be found on a page to be no ending, once, each repeat goes back to the brackets over its own staff',
         thresholds=[('longest', 4, 'bars read from the page',
                      'set without a measurement (UNMEASURED), and left as it is after one: of the 34 repeat ends read on 001-121 it goes against the page at '
                      'one, where a printed ending of 10 bars has a 1 read nearer to the sign as well; without a limit that one stays wrong and two more '
                      'become wrong (18 and 26 bars). Ends that were not read are not counted')],
         reads=['audiveris', 'homr'], evidence=['answers'], makes='mark')
register('ending-start-asked',
         'where only the last bar of a repeat is taken for its first ending and a bracket numbered 1 was read at the first bar of a system inside the same '
         'repeat, the user is asked where the ending begins; without an answer the one bar stays. Of 8 such brackets not taken on the development scores 6 '
         'are not there, so none is offered to be copied. The condition was chosen after the endings had been seen: it asks at 3 repeats, two rightly '
         '(two scores) and one in vain, and was not tested on others',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['answers'], makes='prompt', follows=['first-ending'])
register('ending-longer',
         'where another bracket numbered 1 was read inside a repeat before the bar its first ending is taken to begin at, and not at the first bar of a '
         'system, the ending is played from that bracket (a bracket printed in two pieces is read as two) and listed for review and in the report; where '
         'several others were read it is only listed. The condition and the bars it gives were fixed before scores not seen before were looked at: right '
         'at 5 places of 5 there, and at the one of the development scores it was thought of after. That such an ending is played and not only listed was '
         'decided after that outcome, and 6 right of 6 do not rule out one wrong in three. Without the condition on the first bar of a system two more '
         'brackets of the development scores would be taken, and neither is an ending',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['answers'], makes='mark', follows=['first-ending'])

register('rest-asked',
         'a thick line with a number stands for several bars of rest, and no engine reads it: where the image shows one, how many bars it stands for is asked. '
         'Without it those bars are missing and everything behind them comes too early. What the user says about such a sign is done in any case',
         thresholds=[], reads=[], evidence=['image:rest-sign'], makes='prompt',
         off='on scores not seen before the detector found 2 signs, missed none and took 5 other things for one: too many questions about nothing')
register('note-between',
         'on a staff shared by several voices, a note between their outer ones belongs to the voice whose own note is on the same stem, that is in the '
         'same chord as read: stems up and down tell the voices of a staff apart. Where all are on one stem or have none the page does not say it; '
         'both voices next to the note get it: a note too many can be heard and left out, a missing one is not noticed. Such a note is in the file of the voice only, in none of its lines (the files of a divided voice, all.mid), and so is one told by its stem in a bar the two engines do not read alike, which may be no note at all; the list says so: what is not known to belong to the voice changes neither how many lines it has nor what they sing. The price: where it is the note of that line, the line does not have it. All of them are listed, one item for a staff of a system, those told by their stem too: where the first voice stands under the whole chord of the other they go to the wrong one, with the outer note. Where both get them on many systems of the same voices they are listed as one item: such a staff may be no staff of voices at all, but a keyboard. '
         '(On the development scores the chord told it at 75 of the 81 places where the page says it, all 75 right; at 15 the page does not say it, 6 are misreadings)',
         thresholds=[('many', 10, 'systems of the piece with such a note, for the same voices: from here on one item for all',
                      'set without a measurement (UNMEASURED), after the development scores had been seen: there no staff has more than 6. It changes how much is listed, never a note')], reads=['adopted'], evidence=['voices'], makes='mark')
register('own-note-first',
         'where a single line (a track of all.mid, a file of a divided voice) has to leave a note of the voice out, the own notes of the voice stay '
         'whole and a note it has besides from the chord of a shared staff (note-between) goes: the outer note is the line of that voice, the one '
         'between was added to it. An added note is in a line only while no own note is left out or shorter for it; else the lines are those of the own '
         'notes alone. In the file of the voice too an added note tied on neither breaks off nor takes away an own one of the same pitch. That file '
         'keeps both, and they are listed. Of notes that are all its own the lowest stays in one line, as before',
         thresholds=[], reads=['adopted'], evidence=['voices'], makes='mark')
register('tie-own-staff',
         'where a voice stands on two staves or more, a tie is joined to the next note of its own staff only: which of the staves it is, is counted from the top among '
         'those of the voice. Joined by the pitch alone, the other staff singing that pitch took the tie or broke it, and a held note was struck again. Where the voice '
         'stands on another number of staves from one system to the next, which staff goes on is not told, and the pitch decides as before. '
         '(On the development scores 34 places in 4 scores, 21 of them in one: 32 came out right, 1 was wrong before and after, the bar being misread, and at 1 the note '
         'was lost, its tie finding no partner in a misread bar while the other staff held the pitch. That is why such a note of a voice on several staves is left out only where its pitch sounds from its '
         'beginning to its end, and not, as elsewhere, wherever it sounds at its beginning; this was thought of after the place had been seen. At least 17 of the 34 had been seen before, so they are no independent check. Two '
         'staves whose lines cross were not among them: there is only a made-up example of that. The scores kept apart have too few such places: they are no independent evidence)',
         thresholds=[], reads=['adopted'], evidence=['voices'], makes='tie')
register('tied-note-no-line',
         'a note tied on whose next note of that pitch does not follow on ends as long as it is written, and the file of the voice has it, but where that pitch sounds already when it begins (for a voice on several staves: from its beginning to its end). The single lines '
         '(a track of all.mid, a file of a divided voice) are without it: whether the voice divides, and which line sings which note, is reckoned as if it '
         'were not there, and each of these notes is listed. '
         '(Two ways of putting them into the lines were sent back by the check on the scores kept apart: more lines became worse than a third of those that became better. '
         'Why it was so there has not been told to those who write the rules. On the development scores the first way, reckoning the lines with these notes, was seen to push out other '
         'notes and to make voices divide anew; the second, putting them only where a line is empty, made 85 bars of a line better and 5 worse. So they are left out of the '
         'lines, by decision and not because the notes are wrong: on the development scores all of them are printed)',
         thresholds=[], reads=['adopted'], evidence=['voices'], makes='mark')
register('rest-beside',
         'a note alone on a staff shared by several voices is sung by all of them, unless one of them rests there: where both engines read a rest of '
         'another line at the moment of the note, the voice of that line does not get the note. The rest stands above the note or below it, and that says '
         'whose rest it is; with more than two voices on the staff only the outermost one on that side is held to rest. A rest one engine alone reads is '
         'not enough, and a rest of the whole bar is left aside. '
         '(On the development scores 98 notes in 6 scores, all 98 with that rest on the page, 62 of them in one score; of 36 rests one engine alone read 12 were there: '
         'taking those too would do 24 wrong. The condition was set after these 98 had been seen, so these scores are no independent check of it. At 32 of the 98 the voice numbers of '
         'Audiveris name the other line, and the page bears out the heights. Where the lines cross, so that the note of the lower voice stands above the rest of the '
         'upper one, the heights say the wrong voice. On the scores kept apart from development it met too few places to judge by a share; all of them came out right and nothing worse)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['voices'], makes='mark')
register('bar-rest-beside',
         'on a staff shared by several voices, a line that both engines mark with a rest of the whole bar does not sing the notes of the other line in that bar: they '
         'were given to every voice. Whose rest it is, is told as in rest-beside, and all the notes of the bar have to stand on the same side of it. Left as it was: a bar with two '
         'notes at once, and one where an engine reads the rest shorter than the bar. The two conditions, that no two notes sound at once and that all stand on one side, are there '
         'to change less: there was no example to measure either on. '
         '(On the development scores 8 bars in 3 scores, 5 of them in one, all 8 right on the page; of 24 bars where one engine alone reads such a line 1 has it, so that is not enough. '
         'The condition was set after these had been seen: these scores are no independent check of it. The scores kept apart from development had no such bar, so there is no independent '
         'evidence at all. If a page shows it wrong once, it is to be switched off and measured again. '
         'Of both rules on rests: where the note left out goes on from one tied to it, that one ends as long as it is written. The development scores have 2 such places in 2 '
         'scores, those kept apart none, so there is no independent evidence of this part either)',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['voices'], makes='mark')

LOOKED_UP = 'listed before the pages were looked through for them, and found described in public: '
FROM_KNOWLEDGE = 'UNVERIFIED: common ways to print it as far as is known, for which no public description was found; listed before the pages were looked through for them'
WORDS_SEEN = 'put together after the pages of the development scores had been seen, and scores later looked at for this too: it says how those print it, not how every score does'
USAGE = 'usual words of printed music, not seen in the development scores: not tried'
register('direction-order',
         'words on a page about how often a repeat is played or where to jump ("three times", "D.S. al Fine") say an order the files do not play by '
         'themselves: they are put to the user with an answer to copy, and without an answer nothing is changed. Words of one direction stand on '
         'one line. "Fine" is a word of lyrics too: it counts only in a piece that prints a jump, over a system and with no other word beside it '
         '(4 development scores print such words that were read, and nothing else was taken for them; the patterns were set on the same scores, so that is no test. '
         'On the pieces with a page record 5 print a jump: 3 were read at first, the other 2 are read by the two patterns written after they were seen '
         '(the first letter lost, and written out without an end); nothing else was taken for a jump there, which is no test of the two. An end that is '
         'printed but not in the text reading is left for the user to fill in). The bar a jump is taken after is put into the answer only where the words stand over the last bar of '
         'their line of music (4 of the 5 scores, all 4 right; at the fifth the words end one bar early and the bar was wrong: set after it was seen, one score, not tested). '
         'Lines given to be copied: those for a jump, a number of times, the verses (verses-repeated), only the Nth time (only-end) and double whole notes (breve-asked) '
         'were all right when copied, 14 in all, but there are fewer than ten of each kind. They stay by decision of the user of the project; one that is wrong when copied is a reason to look at its kind again',
         thresholds=[('line', 1, 'height of the tallest of the words: how far their middles may lie apart on one line', UNMEASURED),
                     ('over', 9, 'staff spacing above the first staff of a system: how far up a direction over it stands', UNMEASURED),
                     ('clear', 1, 'staff spacing above the first staff: nearer than this it does not stand over it', UNMEASURED),
                     ('alone', 2, 'height of the word Fine: a word nearer than this stands beside it', UNMEASURED)],
         reads=[], evidence=['page-text', 'answers'], makes='prompt',
         words=[('numbers', ('two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', '10', '[2-9]'), WORDS_SEEN + '. Not "3x" or "x 4": lyrics and notes were read as these'),
                ('nth', ('third', '3rd', 'fourth', '4th', 'fifth', '5th', 'sixth', '6th'), WORDS_SEEN),
                ('jumps', (r'd\s?[.,]\s?s\b\.?', r'ds\.?', r'dal\s+segno', r'd\s?[.,]\s?c\b\.?', r'dc\.?', r'da\s+capo'), 'the usual terms of notation and their abbreviations; only together with al Fine or al Coda, since notes are read as "dS"'),
                ('jumps, first letter lost', (r'[cs]\s?\.',), WORDS_SEEN + ': "D.C. al Fine" read as "C. al Fine" (1 score); only together with al Fine or al Coda'),
                ('jumps, written out', (r'da\s+capo', r'dal\s+segno'), WORDS_SEEN + ': "Da Capo" with nothing read of where it ends (1 score)')])
register('count-left-open',
         'words that leave to the performers how often a passage is repeated ("as many times as desired", "unspecified number of repeats") are put to the user, with a picture of them and the bars of '
         'the repeat read there. No number is right by the page, so no line to copy is given, only how to write one; without an answer nothing is changed. Words of one direction stand on one line '
         '(the first list was put together after the 2 development scores that print such words had been seen, and both are found because of that: it is no test, and '
         'how many others there are, or how often the words mean something else, is not known. Too few places in the scores held back to tell (no evidence apart from the development scores); should it be found to speak up once where it should not, the wording that led to it is taken out)',
         thresholds=[], reads=['adopted'], evidence=['page-text', 'answers'], makes='prompt', follows=['direction-order'],
         words=[('seen', (r'as\s+many\s+times\s+as\s+desired', r'unspecified\s+number\s+of\s+repeats'), WORDS_SEEN),
                ('not seen', (r'any\s+number\s+of\s+times', r'repeat(?:ed)?\s+as\s+(?:often|long|many\s+times)\s+as\s+(?:needed|necessary|you\s+like)', r'repeat(?:ed)?\s+as\s+(?:often|long)\s+as\s+desired',
                               r'repeat(?:ed)?\s+(?:as\s+desired|as\s+needed|ad\s+lib(?:itum)?\.?)'), USAGE)])
register('repeat-on-its-own',
         'words that tell each singer or group to repeat for itself ("repeat individually", "repeat until line ends") are pointed out: no order of the bars plays that, so nothing is asked and nothing is changed. '
         'Words of one direction stand on one line (the first list was put together after the 3 development scores that print such words had been seen, and they are found because of that: it is no test. '
         'Too few places in the scores held back to tell (no evidence apart from the development scores); should it be found to speak up once where it should not, the wording that led to it is taken out)',
         thresholds=[], reads=[], evidence=['page-text'], makes='prompt', follows=['direction-order'], informs=True,
         words=[('seen', (r'repeat(?:ing)?\s+individually', r'repeat\s+until\s+line\s+ends', r'iterari\s+\W?ad\s+lib'), WORDS_SEEN),
                ('not seen', (r'repeat(?:ing)?\s+independently', r'repeat\s+in\s+(?:your\s+)?own\s+time'), USAGE)])
register('ossia-read',
         'the word "Ossia" in a system or right over it is pointed out: two versions of some bars may be printed one behind the other, and then the files play both. Which of '
         'them is to be sung is the user\'s to say, and which bars are the other version is not worked out: no line to copy is given. A word farther over the staff than the staff '
         'is high belongs to a staff that stands apart and is no part of the piece. (Of the development scores one prints it over bars in the line, at two places, and the word was read '
         'at one of them; another prints it at a staff apart. The rule was made after both had been seen. Too few places in the scores held back to tell: no evidence apart from the development scores, and whether the bar named is the right one, '
         'and whether the two versions stand in bars of their own there, was not tested)',
         thresholds=[], reads=[], evidence=['page-text', 'image:staves', 'extents'], makes='prompt', follows=['direction-order'], informs=True,
         words=[('seen', (r'ossia',), WORDS_SEEN)])
register('sign-read',
         'the bar a D.S. goes back to is put into the answer to copy where Audiveris read one sign (segno) in the piece, over a bar that is not behind the jump, and the '
         'question shows the place it was read at. With none, with two or more, or with one over no bar, the user fills it in. Without an answer nothing is changed. '
         '(On the development scores 2 signs in 2 scores, both read, both at the right bar, and in all the pieces none read where there is none; one person looked at the '
         'pages. So few say nothing about how many are read in general. Its reading of the coda sign is not used: all 85 of them were rehearsal marks in a frame or numbers of a tempo. The scores kept apart have too few such places: they are no independent evidence. If one place is found on a page to be filled in wrong, that kind is filled in no more)',
         thresholds=[], reads=['audiveris'], evidence=['extents', 'answers'], makes='prompt')
register('fine-again',
         'where a jump is printed that does not go to a coda, and the text of the whole pages has no Fine for it, the strip over the first staff of every system is read '
         'once more by itself, and a Fine found there, over a system and with no other word beside it, is put into the answer to copy, with a picture of its place. It only '
         'adds to the reading of the whole page and never takes its place: the strips miss one the page has. Without an answer nothing is changed. '
         '(On the development scores 1 Fine of the 4 that belong to a jump was missed on the page; the strip has it, at the right bar. This way was thought of after that one had been '
         'seen. Over all systems of the 5 scores that print a jump the strips give 3 of the 4 and none that is not there; one person looked at the pages. The scores kept apart have too few such places: they are no independent evidence. If one place is found on a page to be filled in wrong, that kind is filled in no more)',
         thresholds=[('strip', 6, 'staff spacing above the first staff of a system: how far up the strip goes', UNMEASURED),
                     ('edge', .2, 'staff spacing above the first staff: where the strip ends', UNMEASURED)],
         reads=[], evidence=['page-text', 'extents', 'answers'], makes='prompt')
register('direction-only',
         'words over a staff such as "2nd time only" say that its voice sings there some of the times only, while the files sing it every time: they are put to '
         'the user with an answer to copy, and without an answer nothing is changed. Words of one direction stand on one line and belong to the first staff down the page. '
         'Where it ends is mostly not printed: the question then leaves it open and says what happens without an answer '
         '(on all the scores looked at 6 such passages in 5 scores were known from the pages, and 5 of them are asked about, the other being a footnote in Japanese that was not read; '
         '6 questions in all, 1 of them needless: there the words speak of a slide. The end the program used to suggest for all of them was right at 3 of 5, too few to copy: only one that is printed is shown (only-end). Inside the program it still serves for one thing, to tell which of these words belong to one passage, so that each passage is asked about once. '
         'The other ways to print it, in six languages, were added later: on the development scores they ask nothing more, one of the questions names one more staff with the same words, and there is no example of any of them. '
         'Whether they are of use is not known: tried on drawn pages alone. Chinese and Japanese are read only where the language of the run (--lang) has them)',
         thresholds=[('line', 1, 'height of the tallest of the words: how far their middles may lie apart on one line', UNMEASURED),
                     ('over', 9, 'staff spacing above a staff: how far up a direction over it stands', UNMEASURED),
                     ('alone', 2, 'height of the words: another word nearer than this stands beside them', UNMEASURED)],
         reads=['adopted'], evidence=['page-text', 'voices', 'answers'], makes='prompt',
         words=[('before', ('1st', 'ist', 'lst', '2nd', '3rd', '4th', 'first', 'second', 'third', 'fourth', 'last', r'[1-9o]\s?x'), WORDS_SEEN + '; ist, lst and ox are readings of 1st and of 2x'),
                ('after', ('1st', '2nd', '3rd', '4th', 'first', 'second', 'third', 'fourth', 'last'), WORDS_SEEN),
                # {n}: which time, one of 'nth' (between it and the word behind it a blank may be missing, and stand between any two Han characters or kana)
                ('nth', (r'[1-9]\s?(?:st|nd|rd|th)', r'[1-9]\s?[ªº°]', r'[1-9]\s?(?:a|da|e|me|re|ere|er|eme|ère|ème)\b', r'[1-9]\s?\.', 'first', 'second', 'third', 'fourth', 'last', 'prima', 'seconda', 'terza', 'ultima',
                         'ersten', 'zweiten', 'dritten', 'letzten', 'premi[eè]re', 'deuxi[eè]me', 'seconde', 'troisi[eè]me', 'derni[eè]re', '[1-9１-９]', '[一二兩两三四]', '最後'), 'numbers and ordinals of the languages, with the ending of a figure as it may be printed or read; which of them stand in such words was not looked up: UNVERIFIED'),
                ('rests', (r'(?:tacet|tacit)\s+(?:on\s+)?(?:the\s+)?{n}\s*times?', r'{n}\s*times?,?\s+(?:tacet|tacit)', r'(?:tacet|tacit)\s+(?P<{x}>[1-9])\s?x', r'(?P<{x}>[1-9])\s?x\s*(?:tacet|tacit)'),
                 LOOKED_UP + '"tacet 1st time", "1x tacet", "2x tacet" (learnmusictheory.net on repeat signs, the MuseScore forum, Kotobank)'),
                ('rests, unverified', (r'tacet\s+(?:la\s+)?{n}\s*volta', r'(?:la\s+)?{n}\s*volta,?\s+tacet',        # Italian
                                       r'{n}\s*mal\s+tacet', r'tacet\s+(?:beim\s+)?{n}\s*mal', r'tacet\s+(?:[aà]\s+)?(?:la\s+)?{n}\s*fois', r'(?:la\s+)?{n}\s*fois,?\s+tacet',        # German, French
                                       r'第?{n}(?:次|遍)不(?:要)?(?:唱|奏)', r'第?{n}(?:次|遍)(?:休息|休止)', r'{n}回目(?:は|わ)?(?:休み|休止|tacet)'), FROM_KNOWLEDGE),
                ('that time', (r'(?:(?:al)?la\s+)?{n}\s*volta', r'{n}回目(?:のみ|だけ)'),
                 LOOKED_UP + 'prima and seconda volta as the first and second time (the glossary of beethoven.de, Merriam-Webster), the Japanese for "2nd time only" (glossaries for wind bands)'),
                ('that time, unverified', (r'(?:play|sing|solo|enter)s?\s+(?:only\s+)?(?:on\s+)?(?:the\s+)?{n}\s*times?', r'on\s+(?:the\s+)?{n}\s*times?',        # English
                                           r'(?:solo|solamente|soltanto)\s+(?:(?:al)?la\s+)?{n}\s*volta', r'(?:(?:al)?la\s+)?{n}\s*volta\s+(?:sola|solo|soltanto)', r'(?:nur\s+|erst\s+)?beim\s+{n}\s*mal',        # Italian, German
                                           r'(?:seulement\s+)?(?:[aà]\s+)?(?:la\s+)?{n}\s*fois(?:\s+seulement)?',        # French
                                           r'第{n}(?:次|遍)(?:才|再)?(?:唱|奏(?!\s*完)|加入)', r'(?:只|僅|仅)(?:在)?(?:唱|奏)?第{n}(?:次|遍)', r'{n}回目から'), FROM_KNOWLEDGE),
                ('that time, alone, unverified', (r'(?:2\s?nd|second|last)\s+time',), FROM_KNOWLEDGE + '. Only where no other word stands beside it: words of lyrics too. Not "1st time", which names a first ending, nor the third and later ones, which say how often'),
                ('on the repeat, unverified', (r'(?:(?:play|sing|enter|only)s?\s+)?on\s+(?:the\s+)?repeat', r'repeat\s+only', r'(?:nur\s+|erst\s+)?bei\s+(?:der\s+)?wiederholung', r'(?:seulement\s+)?[aà]\s+la\s+reprise(?:\s+seulement)?',
                                               r'(?:反覆|反復|反复)(?:時|时)(?:才)?(?:加入|唱|奏)', r'(?:繰り?返し?|くり返し?|くりかえし|リピート)(?:時|のとき|の時)(?:のみ|だけ)?'), FROM_KNOWLEDGE),
                ('after the jump, unverified', (r'(?<!repeat )(?<!repeats )(?:(?:play|sing|only)\s+)?on\s+(?:the\s+)?d\s?\.?\s?[sc]\b\.?', r'd\s?\.\s?[sc]\s?\.?\s+only'),
                 FROM_KNOWLEDGE + '. Not "no repeats on D.S.", which says how the bars are played and not who sings'),
                ('every time, unverified', (r'both\s+times', r'(?:le\s+)?due\s+volte', r'beide\s+male', r'les\s+deux\s+fois', r'(?:兩|两|二)(?:次|遍)(?:都|皆|均)(?:唱|奏)'),
                 FROM_KNOWLEDGE + '. Asks nothing: it says that such words before it over the same staff no longer hold')])
register('only-end',
         'where the end of such a passage (direction-only) is printed, it is put into the answer and the line can be copied: such words stand again over the same staff in brackets, or the '
         'words stand in the last bar of the repeat. Not where another word stands beside the words. Everywhere else the end stays open '
         '(chosen after the 5 passages of the development scores had been seen: 3 of them in 2 scores get their end and all 3 are right, the end of the other 2 stays open; not tested on other scores)',
         thresholds=[], reads=['adopted'], evidence=['page-text', 'voices'], makes='prompt', follows=['direction-only'])
register('verses-numbered',
         'numbers with a point behind them (1. 2. 3.) at the left of the words under a staff, under each other and rising, number the verses of a strophic passage. Where no '
         'repeat is read in that system the files play it once, and the user is asked how often it is sung; without an answer nothing is changed. The first number is 1 or 2 and '
         'the second 1 or 2 more (verses of odd numbers under one staff and even ones under the other are printed so); after that some may be missing, as they are when one is not read '
         '(on the pieces with a page record 3 of 3 such pieces are found and nothing else. The way was changed twice after these had been seen, so that is no test: '
         'how many are missed elsewhere is not known)',
         thresholds=[('left', 1, 'staff spacing: how far the numbers may stand apart from left to right', UNMEASURED),
                     ('before', 2, 'staff spacing: how far the numbers may stand to the left of the bar they belong to', UNMEASURED)],
         reads=['adopted'], evidence=['page-text', 'voices', 'answers'], makes='prompt')
register('verses-repeated',
         'more than two numbered verses (verses-numbered) in the bars of a repeat that was read: it is played twice, and the user is asked whether it is sung once for each verse, '
         'with the last number read put into the line to copy. Where only odd or only even verses stand there, or the last number does not stand in line with the others, the number is left open. Without an answer nothing is changed '
         '(set after the result had been seen, on two scores, not tested: 7 repeats with numbered verses, the last number right at all 7, 5 of them have more than two)',
         thresholds=[('even', 0.5, 'height from one verse to the next: how far a number may stand from its place in the row', UNMEASURED)],
         reads=['adopted'], evidence=['page-text', 'voices', 'answers'], makes='prompt')
register('direction-who',
         'a name of a voice printed over a staff inside a line of music says that somebody else sings from there, or joins: where the staff is not given to '
         'that voice, it is put to the user, and without an answer nothing is changed. The line to answer with leaves the last bar open. A text is such a name only where nothing stands beside the names but the words '
         'listed here. How far it holds is not printed: the last bar in the question is a guess and is said to be one. It used to stand in a line to be copied: of 11 such lines on 4 scores 5 had a wrong end '
         '(on all the scores looked at 13 questions in 4 scores, none needless: the staff was given to a wrong voice at each. 9 of the 11 places known from the pages are asked about, at the other 2 '
         'the names were not read. 1 more place is missed: a name was read over a staff given to a wrong voice, and nothing is asked. '
         'Names, words and the rule for the end were set after these scores had been seen, so none needless is no test)',
         thresholds=[('join_back', 0.3, 'height of a word: how far the next word may begin before the end of the one before', UNMEASURED),
                     ('join', 1.2, 'height of the words: the widest gap between two words of one text', UNMEASURED),
                     ('line', 0.5, 'height of the words: how far their middles may lie apart on one line', UNMEASURED),
                     ('two_lines', 2, 'height of the upper line: how far the second line of a name in two lines may stand below it, and to the side of its left end', UNMEASURED),
                     ('above', 10, 'staff spacing above the first staff of a system, where no staff stands over it: names further up are not looked at', UNMEASURED),
                     ('slack', 1, 'staff spacing: how far a name may stand to the right of the note it begins at, or to the left of its bar', UNMEASURED)],
         reads=['adopted'], evidence=['page-text', 'voices', 'answers'], makes='prompt',
         words=[('S', (r'sopr?(?:ano|ani)?s?',), WORDS_SEEN), ('Mz', (r'mezzos?(?:\s*-?\s*sopr?(?:ano)?s?)?',), WORDS_SEEN), ('A', (r'alt(?:o|i|us)?s?', r'contraltos?'), WORDS_SEEN),
                ('T', (r'ten(?:or|ore|ori)?s?',), WORDS_SEEN), ('Bar', (r'barit?(?:one?)?s?',), WORDS_SEEN), ('B', (r'bass(?:es|i|o|us)?',), WORDS_SEEN),
                ('beside', (r"[\s/&,+().:;'’\[\]-]", r'and\b', r'e\b', r'und\b', r'et\b', r'high\b', r'low\b', r'solo\b', r'soli\b', r'tutti\b', r'all\b', r'only\b', r'div\b', r'unis\b', r'legato\b',
                            r'dolce\b', r'espress\b', r'cresc\b', r'dim\b', r'non\b', r'vib(?:rato)?\b', r'sempre\b', r'marcato\b', r'parts?\b', r'mp\b', r'mf\b', r'p\b', r'f\b', r'pp\b', r'ff\b', r'\d+\b'),
                 WORDS_SEEN + ': what may stand beside the names'),
                ('of its own', ('ten', 'alt', 'bar'), 'words that mean something else too (ten. is tenuto): a name only beside another one')])

register('keyboard-braced',
         "a brace at the left of two staves that neither has the name of a voice nor words under it: they are a keyboard's, also where neither engine reads the brace. A brace alone "
         'does not say so: two parts of one voice are braced too, and a bracket beside a staff that was not found can look like one. (In the development scores 76 pairs taken for something else had a '
         'brace, 43 of them a keyboard on the page; with the two conditions 30 are left, in five scores, all a keyboard. The conditions were chosen after those that are none had been '
         'seen, so this has to be tried on scores not looked at. Known cost: where a piano has a third staff for a few bars, that staff is taken for a voice, and one score has 24 more bars to look at for it)',
         thresholds=[('words', 2, 'words of lyrics under a staff from which on it is sung', UNMEASURED)], reads=[], evidence=['page-text', 'image:brace'], makes='layout')
register('keyboard-same-clefs',
         "a system with the clefs of other systems whose keyboard staves are known has its keyboard on the same staves: a brace is missed on one system and read on the next",
         thresholds=[('systems', 2, 'systems with those clefs that agree on the keyboard staves', UNMEASURED),
                     ('stray words', 5, 'words read under a staff, below which they can be stray (a dynamic, words of the staff above)', UNMEASURED),
                     ('stray', 0.25, 'share of the most words under a voice of the system, below which they can be stray', UNMEASURED)],
         reads=[], evidence=['clef', 'page-text', 'other-systems'], makes='layout')
register('keyboard-same-count',
         'on a page where few words are read under any staff neither the words nor the clefs read speak against a keyboard: the systems with as many staves decide, where they all agree',
         thresholds=[('systems', 5, 'systems of that many staves with the keyboard on the same staves', UNMEASURED),
                     ('words', 5, 'words under a staff on the average, below which the page is one the text reading reads badly', UNMEASURED)],
         reads=[], evidence=['page-text', 'other-systems'], makes='layout', follows=['keyboard-same-clefs'])
# Four rules here have never been tried on a real page: keyboard-wordless, instrument-named, solo-numbered and name-without-number are without effect
# on 232 scores, or covered by the rules after them (2026-12-26). They stay in use because without them it is worse and nothing says so (made-up examples,
# tests/test_rules_never_tried.py), and where one of them decides, the user is asked about it (voices.untried).
# Without keyboard-wordless: the two staves of the piano become two more voices.
register('keyboard-wordless',
         'in a piece with a keyboard, the two lowest staves of a kind of system, a treble over a bass clef, are the keyboard where they never have words while every staff above has some',
         thresholds=[('systems', 5, 'systems with that many staves', UNMEASURED), ('share', 0.9, 'share of those systems without words there, and with these clefs', UNMEASURED),
                     ('words', 5, 'words under each staff above in at least one of them', UNMEASURED)],
         reads=[], evidence=['clef', 'page-text', 'other-systems'], makes='layout', follows=['keyboard-same-clefs', 'keyboard-same-count'])
register('illustration-aside',
         "a system of staves smaller than the piece's, over part of the width and without words, is an illustration (the ranges of the voices, an example), no music of the piece",
         thresholds=[('size', 0.87, "the piece's usual staff spacing", UNMEASURED), ('width', 0.6, "the usual width of the piece's systems", UNMEASURED)],
         reads=[], evidence=['extents', 'page-text', 'other-systems'], makes='layout')
register('one-staff-aside',
         'one staff alone over part of the width, in a piece whose systems have more, is an ossia, a boxed text or a line sung alone: the user is asked, and until then it is no part of the piece',
         thresholds=[('width', 0.6, "the usual width of the piece's systems", UNMEASURED)], reads=[], evidence=['extents', 'other-systems'], makes='layout')
register('roles-carried',
         'a system for which no keyboard was found, with as many staves as the one before, which has one, is laid out as that one',
         thresholds=[], reads=[], evidence=['other-systems'], makes='layout', follows=['keyboard-same-clefs', 'keyboard-same-count', 'keyboard-wordless'])
register('percussion-clef', "a staff with a percussion clef has no pitch: it is an instrument's", thresholds=[], reads=[], evidence=['clef'], makes='layout')
register('role-by-place',
         "what a staff is taken for first: above the keyboard a voice, below it or without one a voice where words stand under it (or under another staff of the system) or a voice's name stands "
         "before it, else an instrument; all of them instruments in a piece with words under hardly any system",
         thresholds=[('sung', 0.2, "share of the piece's systems with words under a staff, below which nothing in it is sung", UNMEASURED)],
         reads=[], evidence=['page-text', 'other-staves', 'other-systems'], makes='layout', follows=['roles-carried', 'percussion-clef'],
         departs='it cannot be left out: every staff has to be taken for something')
# without it (never tried on a real page, see keyboard-wordless): the staff of a flute is a voice of the choir, named by its place
register('instrument-named', "a staff with an instrument's name before it is no voice, also behind the name of a voice or the word Solo (these two: not tried on a real page). On scores kept apart for testing the staves "
         "the added names decide otherwise were right, but fewer than the 15 needed to tell; none had Solo before an instrument", thresholds=[], reads=[], evidence=['page-text'], makes='layout',
         words=[('percussion', ('perc', 'percussion'), 'usual words of printed music; one development score has them, nine staves, each looked at on its page'),
                ('whole words', ('violins', 'viola', 'violas', 'violoncello', 'celli', 'contrabass', 'flutes', 'piccolo', 'recorder', 'recorders', 'oboe', 'oboes', 'clarinet', 'clarinets', 'bassoon', 'bassoons',
                                 'saxophone', 'saxophones', 'horn', 'horns', 'trumpet', 'trumpets', 'trombone', 'trombones', 'tuba', 'timpani', 'drum', 'drums', 'marimba', 'vibraphone', 'glockenspiel', 'xylophone',
                                 'triangle', 'tambourine', 'cymbal', 'cymbals', 'chimes', 'cajon', 'djembe', 'harpsichord', 'cembalo', 'celesta', 'synth', 'klavier', 'orgel', 'orgue', 'organo'), USAGE),
                ('short forms', ('vla', 'vlns', 'vcl', 'gtr', 'picc', 'bsn', 'sax', 'tpt', 'tbn', 'trb', 'timp', 'glock', 'tamb', 'cym', 'cemb'), USAGE + '. None of two letters: fl was read beside a staff of the altos, from specks'),
                ('alone', ('strings', 'brass', 'continuo', 'accompaniment', 'accomp'), USAGE + '. Only where nothing else stands there: such a word is part of other texts too')],
         departs='it cannot be left out: the names of the voices are found from the staves that are left')
register('voice-or-instrument',
         'where the names of a voice and of an instrument stand side by side before a staff (with or, a stroke, a comma or brackets between them) it is the voice, and the user is asked: a part left out of the choir '
         'costs more than one too many. Right after each other they are one name, the instrument\'s. (No development score prints this, and none of the scores kept apart for testing: not tried on a real page)',
         thresholds=[], reads=[], evidence=['page-text'], makes='layout', follows=['instrument-named'])
register('solo-told-apart',
         "'Solo' alone does not say who sings: with two solo staves in a system one without a name is the solo of the voice below it, or the soloist who sang last; an unnamed staff goes on "
         'as the solo of the last system with as many staves',
         thresholds=[], reads=[], evidence=['page-text', 'clef', 'other-staves', 'other-systems'], makes='layout')
# without it (never tried on a real page, see keyboard-wordless): two staves have one name, and one of the two is missing from the list of the voices
register('solo-numbered', 'two solo staves of one system that are still of one name are numbered from the second on', thresholds=[], reads=[], evidence=['page-text', 'other-staves'],
         makes='layout', follows=['solo-told-apart'], departs='it cannot be left out: two staves of a system cannot have one name')
register('number-alone', 'a part number stands only where another part of that voice is named in the piece: else a bar number or a full stop was read as one',
         thresholds=[], reads=[], evidence=['page-text', 'other-systems'], makes='layout')
register('stacked-names',
         'two names printed under each other beside one staff are read row by row; they are used where every row is the name of a voice, a letter alone only as a capital, and what most systems have at that place does not replace them. '
         'The capital was asked for after the results were seen: of the staves read row by row in the development scores three had a small letter alone, and none was print (one speck of '
         'the scan, two pieces of a clef: on a bent page the left end of a staff is found too far right, and the cut runs into the clef). That stays so: reading again from the end seen on '
         'the page made no name better, so the capital is the guard against it; the scores held back have to confirm it',
         thresholds=[('reach', 2, 'staff spacings above and below the staff, up to the middle to its neighbour', 'chosen on one score whose lower letter stands that far below the staff'), ('tall', 2.5, 'staff spacings; taller print is the bracket', UNMEASURED),
                     ('letter', 0.7, 'staff spacings, the least height of a row', UNMEASURED), ('speck', 0.05, 'square staff spacings', UNMEASURED), ('rows', 4, 'rows of names beside a staff at most', UNMEASURED)],
         reads=[], evidence=['page-text'], makes='layout')
register('name-by-layout', 'a name before a staff that was missed or misread is the one most systems with as many voice staves have at that place',
         thresholds=[], reads=[], evidence=['page-text', 'other-systems'], makes='layout', follows=['number-alone'])
register('name-not-credible', 'a name read before two staves of a system, or before a staff whose clef that voice is never written in, is a misreading',
         thresholds=[], reads=[], evidence=['page-text', 'clef', 'other-staves'], makes='layout')
register('two-groups',
         'names that run through the voices from the top twice beside the staves of one system look like two groups of singers (two choirs, or a choir and soloists): the question about them says so '
         'and how to name the staves of each group. No name is used for it and no staff is given to another voice',
         thresholds=[('common', 3, 'names that stand in both runs', UNMEASURED + ': thought of, not tried against other numbers; of the 174 development pieces only one (182) has such names, and the wording comes from it')],
         reads=[], evidence=['page-text'], makes='prompt')
register('solo-printed-over',
         'words over the top staff of a system that can mean a line sung alone or by a few are told under the question who sings the staves, with the place and as they were read; no name is changed',
         thresholds=[], reads=[], evidence=['page-text'], makes='prompt',
         words=[('Solo', ('solo', 'soloist', 'soli', '獨唱', '领唱', '領唱', '独唱', 'ソロ'), WORDS_SEEN + '. The Chinese and Japanese words: ' + USAGE + '. Of 61 layouts asked about, 10 have such a word: 8 are a solo or a descant, 2 are not; of the 51 without, 4 are'),
                ('Descant', ('descant',), WORDS_SEEN), ('Small Group', ('small group',), WORDS_SEEN)])
register('solo-before',
         'where a staff stands in the place a solo had in the last system with as many voice staves, the question who sings it says so; no name is changed',
         thresholds=[], reads=[], evidence=['other-staves', 'other-systems'], makes='prompt')
register('descant-letter', 'a D alone beside a staff can stand for Descant: the question who sings it says so; no name is changed',
         thresholds=[], reads=[], evidence=['page-text'], makes='prompt')
register('brace-with-words',
         "where the image shows a brace at two staves and words read under them kept them from being a keyboard's, the question who sings them says so; nothing is changed",
         thresholds=[], reads=[], evidence=['page-text', 'image:brace'], makes='prompt')
register('percussion-elsewhere',
         'where a staff taken for a voice stands in the place of one with a percussion clef in other systems with as many staves, the question who sings it says so; nothing is changed',
         thresholds=[], reads=[], evidence=['clef', 'other-systems'], makes='prompt')
register('system-cut-doubt',
         'a page is pointed out as one whose systems may be cut wrong where two staves under each other are in two systems, neither has a line at its left end, and a system of '
         'the page has another number of staves than most of the piece; nothing is changed. (Set after the development pages had been seen: of 15 pages it named there 12 were cut or read wrong and 3 right, '
         'and 1 of 8 pages cut off at the left by the scan was missed. Four tests written down before did not tell the pages apart. To be tried on scores not looked at. It looks only at two staves under each other that are in two systems, so it cannot see '
         'two systems taken for one, nor a staff that was not found: a page it does not name may be cut wrong too)',
         thresholds=[], reads=[], evidence=['image:left-line', 'other-systems'], makes='prompt', informs=True)
register('join-line',
         'the question whether two systems are one says that this program takes them to be one where the staves add up, down the page, to the number that more than half of the systems of the piece have (systems of '
         'one staff not counted). No line is given to be copied: the numbers are named, the user puts them in. It goes by numbers of staves alone, not by notes or names (of 33 such places on 4 development scores 27 were taken to be one and all were '
         'right; of the other 6, 5 were two systems and 1 was one). They used to be given to be copied: of 25 such lines on 3 scores every one put staves of one system together, but 22, handed in alone, left it with a staff still missing, '
         'and 4 did so with all the lines of their page together. So the question asks for all of a page in one answer. One place that is taken to be one and is not is a reason to turn this off',
         thresholds=[('most', 0.5, 'share of the systems of more than one staff', 'convention: more than half')], reads=[], evidence=['other-systems'], makes='prompt')
register('staff-more-elsewhere',
         'where several voices are put on one staff because other systems have a staff more, the question says which systems these are and that the file of that voice gets the notes of this staff too; no name is changed',
         thresholds=[], reads=[], evidence=['page-text', 'other-staves', 'other-systems'], makes='prompt')
register('names-completed', 'the staves without a name in the system that names the most voices are the missing partner of a numbered name, or are named by their clef',
         thresholds=[], reads=[], evidence=['page-text', 'clef', 'other-staves'], makes='layout', departs='it cannot be left out: every voice needs a name')
register('names-by-clef',
         'in a piece without names the voices are named by clef and place in the fullest system; one treble and one bass staff are two voices each where they mostly hold two notes at a time',
         thresholds=[('shared', 0.25, "share of a staff's bars with notes in which two sound together, above which it holds two voices", UNMEASURED)],
         reads=['adopted'], evidence=['clef', 'other-staves', 'other-systems'], makes='layout', departs='it cannot be left out: every voice needs a name')
# without it (never tried on a real page, see keyboard-wordless): 'S' beside S1 and S2 is one voice more, and neither of the two sings there
register('name-without-number', 'a name without a number in a piece whose voices of that name are numbered does not say which one it is: it is not used',
         thresholds=[], reads=[], evidence=['page-text', 'other-systems'], makes='layout')
register('name-printed', 'the name printed before a staff is the voice that sings it, where no other rule had a reason to change it; the record keeps the words as they were read',
         thresholds=[], reads=[], evidence=['page-text'], makes='layout', departs='it cannot be left out: it changes nothing, it only says where the name is from')
register('names-of-the-piece', 'a system with as many voice staves as the piece has takes the voices of the piece in their order, unless every staff is named in print',
         thresholds=[], reads=[], evidence=['page-text', 'other-systems'], makes='layout', departs='it cannot be left out: every voice staff needs a voice')
register('names-in-order', "in a system with fewer staves the named ones fix the place, and the others take the piece's voices between them that suit their clef",
         thresholds=[], reads=[], evidence=['page-text', 'clef', 'other-systems'], makes='layout', departs='it cannot be left out: every voice staff needs a voice')
register('names-spread', "without a name to hold on to, the piece's voices are spread over the staves there are, by clef and in order",
         thresholds=[], reads=[], evidence=['clef', 'other-systems'], makes='layout', departs='it cannot be left out: every voice staff needs a voice')


# The detectors: what the page image shows, measured where the engines do not tell or do not agree (pipeline/page_image.py,
# and staves.py for the staves). A rule that looks at one names it in its evidence as image:<name>. A detector is
# registered with
#   name        as rules name it (image:<name>)
#   function    module.function that measures it
#   what        one sentence: what it finds on the page
#   thresholds  every number the function uses, as for a rule (name, value, relative to, where it comes from); a
#               convention of image processing (a grey level's range, pixel neighbourhoods) is named as such
#   reads       the image it is given: gray (the page as it is), binary (the page binarised by Otsu's threshold), and
#               staves (where the staves are)
#   used_by     the rules that read it, or 'fuse_page' and the like where it is called with no rule to switch it off
# A known limit: the numbers are checked against the code by value (tests/test_detectors.py), and the code writes them
# out. So a name such as two, four, least or lines stands for every place the function writes that value, places
# that have nothing to do with each other but the number: what is registered is the numbers, not the thresholds, and
# there are more thresholds than names. Changing one of those places means giving it a name of its own. One name for
# each threshold needs the code to take its numbers from here (rules.value), which is left for when page_image.py and
# staves.py are put in order, after 2B.
Detector = collections.namedtuple('Detector', 'name function what thresholds reads used_by')
DETECTORS = {}
IMAGE = {'gray', 'binary', 'staves'}
GREY = ('ink', 140, 'grey level (0 black, 255 white)', UNMEASURED)
CONVENTION = 'a convention of image processing'


def detector(name, function, what, thresholds, reads, used_by):
    """enter a detector; anything missing or unknown is refused"""
    if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', name) or name in DETECTORS:
        raise ValueError(f'detector name {name!r}: malformed or registered twice')
    if not re.fullmatch(r'[a-z_]+\.[a-z_]+', function) or not isinstance(what, str) or not what.strip():
        raise ValueError(f'{name}: a detector needs its function (module.function) and what it finds')
    for t in thresholds:
        if len(t) != 4 or not all(isinstance(x, str) and x.strip() for x in (t[0], t[2], t[3])) or not isinstance(t[1], (int, float)):
            raise ValueError(f'{name}: a threshold needs a name, a number, what it is relative to and where it comes from: {t!r}')
    if not reads or not set(reads) <= IMAGE:
        raise ValueError(f'{name}: unknown image {sorted(set(reads) - IMAGE)}')
    if not used_by or not all(u in REGISTRY or re.fullmatch(r'[a-z_]+', u) for u in used_by):
        raise ValueError(f'{name}: used by what? {used_by!r}')
    DETECTORS[name] = Detector(name, function, what, tuple(tuple(t) for t in thresholds), tuple(reads), tuple(used_by))


detector('staves', 'staves.detect', 'the five-line staves of a page: where their lines run and how far apart they stand '
         '(with the functions of staves.py it calls; the binarisation is common.binarize)',
         thresholds=[('SMALL', 0.72, "the page's staff spacing (a second look for smaller staves)", UNMEASURED),
                     ('FAINT', 10, 'grey levels darker than the paper: a pale line', UNMEASURED),
                     ('FAINT_SHARE', 70, 'percent of the points of a pale line', UNMEASURED),
                     ('sample', 60, 'columns sampled for the spacing; and pixels, the least width of a strip', UNMEASURED),
                     ('margin', 0.1, 'page width left out either side of the sample', UNMEASURED),
                     ('margin_to', 0.9, 'page width where the sample ends', UNMEASURED),
                     ('runs_black', 64, 'pixels: the longest black run counted', UNMEASURED),
                     ('runs_white', 256, 'pixels: the longest white run counted', CONVENTION),
                     ('lines', 5, 'lines of a staff; and pixels around a line, the window looked in for its ink', 'the staff'),
                     ('least', 3, 'pixels: the least white run, and the least thickness; strips a staff is seen in', UNMEASURED),
                     ('two', 2, 'pixels either side of a line; staff spacing of white that ends a staff; strips of overlap', UNMEASURED),
                     ('four', 4, 'of the 5 lines inked at the end of a staff; strips a staff may skip', UNMEASURED),
                     ('mask_min', 15, 'pixels: the least length of a line', UNMEASURED), ('mask', 2.2, 'staff spacing: the length of a line', UNMEASURED),
                     ('row', 0.45, 'width of the strip a line row inks', UNMEASURED),
                     ('thin', 0.32, 'staff spacing: the thickest thin line', UNMEASURED), ('heavy', 0.45, 'staff spacing: the thickest heavy line', UNMEASURED),
                     ('gap_min', 0.7, 'staff spacing between two lines', UNMEASURED), ('gap_max', 1.35, 'staff spacing between two lines', UNMEASURED),
                     ('even', 0.3, 'staff spacing: how far the gaps may differ', UNMEASURED),
                     ('slope', 0.06, 'rise over run of a staff from strip to strip; and staff spacing per pixel two parts of one staff may stand apart', UNMEASURED),
                     ('step', 0.5, 'staff spacing a line may move from one strip to the next; two candidates on the same lines', UNMEASURED),
                     ('step_far', 0.8, 'staff spacing, across a skipped strip', UNMEASURED),
                     ('pale_w', 30, 'pixels: the least width of a stretch for pale lines', UNMEASURED), ('pale_ws', 6, 'staff spacing: its width', UNMEASURED),
                     ('paper', 0.35, 'staff spacing above and below a pale line', UNMEASURED),
                     ('strip', 7, 'staff spacing: the width of a strip', UNMEASURED),
                     ('short', 12, 'staff spacing: the shortest staff', UNMEASURED),
                     ('clash', 4.6, 'staff spacing: two staves this close are one', UNMEASURED)],
         reads=['gray'], used_by=['staff-from-engine', 'join-groups'])
detector('systems', 'page_image.group_systems', 'the staves of a page that one line down their left edge joins into a system',
         thresholds=[('JOIN', 0.9, 'gap between two staves the line must cover', UNMEASURED),
                     ('LEAN', 0.06, 'rise over run of the line', UNMEASURED),
                     ('white', 255, 'grey level', CONVENTION),
                     ('block', 15, 'pixels: the least block of the local threshold', UNMEASURED),
                     ('block_share', 60, 'page widths: the block is the width over this', UNMEASURED),
                     ('local', 12, 'grey levels under the mean of the block', UNMEASURED),
                     ('pale', 215, 'grey level: lighter is no ink', UNMEASURED),
                     ('reach', 3, 'staff spacing left of where the staves begin; and the least width of the dilation, pixels', UNMEASURED),
                     ('widen', 4, 'staff spacing over the width of the dilation', UNMEASURED)],
         reads=['gray', 'staves'], used_by=['fuse_page'])
detector('left-line', 'page_image.left_line', 'the line at the left end of a staff: how much of its height it covers where the five lines begin',
         thresholds=[('EDGE', 0.9, 'height of the staff the line covers', UNMEASURED), ('LEAN', 0.06, 'run over rise: how far the line may lean', UNMEASURED),
                     ('STARTS', 14, 'staff spacing left of where the staff is said to begin: from there its lines are looked for', UNMEASURED),
                     ('right', 10, 'staff spacing right of it', UNMEASURED), ('run', 2, 'staff spacing the lines must go on for', UNMEASURED),
                     ('whole', 0.9, 'of that run, the share with four of the five lines', UNMEASURED), ('thick', 0.15, 'staff spacing either side of a line', UNMEASURED),
                     ('near', 0.6, 'staff spacing either side of where the lines begin', UNMEASURED),
                     ('lines', 5, 'the lines of a staff', CONVENTION), ('widen', 4, 'staff spacing over the width of the dilation; and how many of the five lines must be there', UNMEASURED),
                     ('least', 3, 'pixels: the least width of the dilation', UNMEASURED)],
         reads=['binary', 'staves'], used_by=['system-cut-doubt'])
detector('brace', 'page_image.braces', 'the brace at the left of two staves: a stroke through the gap between them with its tip to the left',
         thresholds=[('SWING', 0.2, 'staff spacing the tip stands left of both arms', 'the middle of the empty stretch (0.10 to 0.28) between the pairs that are a keyboard and the others, in the first development scores'),
                     ('inset', 0.2, 'staff spacing left out at either end of the gap', UNMEASURED), ('left', 3.5, 'staff spacing left of the staves', UNMEASURED),
                     ('right', 3, 'staff spacing right of where the staves begin; pixels, the least width; a third of the spacing, the breaks closed', UNMEASURED),
                     ('ends', 0.5, 'staff spacing the stroke may fall short at either end', UNMEASURED),
                     ('narrow', 0.3, 'staff spacing: its least width', UNMEASURED), ('wide', 2.5, 'staff spacing: its largest width', UNMEASURED),
                     ('parts', 15, 'the stroke is measured in so many parts; and pixels, the least height', UNMEASURED),
                     ('tip_from', 5, 'the first part the tip may be in', UNMEASURED), ('tip_to', 9, 'the last', UNMEASURED), ('neighbours', 8, 'pixels around one', CONVENTION)],
         reads=['binary', 'staves'], used_by=['keyboard-braced'])
detector('barlines', 'page_image.image_barlines', 'the bar lines of a system: ink down every staff from top line to bottom line at one x',
         thresholds=[('THR', 0.95, 'height of a staff the line covers', UNMEASURED),
                     ('near', 0.3, 'staff spacing: how far a line may stand from staff to staff', UNMEASURED),
                     ('staves', 0.7, 'staves of the system the line crosses', UNMEASURED),
                     ('least', 2, 'staves the line crosses (where the system has more than one); window half-widths', UNMEASURED),
                     ('one_line', 1.2, 'staff spacing: hits closer than this are one line', UNMEASURED),
                     ('edge', 3, 'staff spacing: a line nearer the start of the staff is its left edge, nearer its end the end', UNMEASURED),
                     ('SLANT', 0.04, 'run over rise: the most a system\'s bar lines may lean (a system whose lines lean this far says so)', 'measured: the largest lean taken is 0.0235 on 001-121 (250 systems of 2320 lean) and 0.034 on 122-207; set above both, not from them'),
                     ('SLANT_STEP', 0.15, 'staff spacing the bottom staff moves from one slant tried to the next', UNMEASURED),
                     ('GROWN', 0.08, "share of a staff's rows where ink grows out of a line's side: above it on every staff, a stem", 'measured (staff lines left out LINE_ROWS either side): on 001-121, of the columns at a bar line (37811 staff columns) 95% have 0.026 or less and 99% 0.068, of the other columns passing the test on a staff (28672) 10% have 0.063 or less and half 0.171; on 122-207 the bar lines\' 99% is 0.068, the others\' 10% 0.057 and half 0.164. Set above the bar lines\' 99%, before the systems were looked at'),
                     ('GROWN_REACH', 0.4, 'staff spacing ink must run on from a line\'s edge to have grown out of it', UNMEASURED),
                     ('COLUMN', 0.8, "height of the staff a column covers to count in a line's width", UNMEASURED),
                     ('LINE_ROWS', 0.2, "staff spacing either side of a staff line's middle taken as the line where ink grows out of a line", 'convention: a staff line is about 0.13 staff spacing thick (SMuFL staffLineThickness), so 0.2 either side covers it with room for a scan; in staff spacings, it holds at every resolution')],
         reads=['binary', 'staves'], used_by=['join-groups', 'bar-count', 'image-bar-lines'])
detector('cross-heads', 'page_image.cross_head', 'whether a notehead is drawn as a cross: ink in its four corners, little in the middle of its sides, no white shut in',
         thresholds=[GREY, ('window', 1.6, 'staff spacing: half the window; and the height of a stem', UNMEASURED),
                     ('lines', 0.75, 'width of the window a staff line inks', UNMEASURED),
                     ('centre', 3, 'times the window is centred on the ink; and the cells of the grid over the head', UNMEASURED),
                     ('last_cell', 2, 'cells of the 3 x 3 grid (the last of them)', 'the grid'),
                     ('box_h', 0.7, 'staff spacing: half the height of the box to centre in', UNMEASURED),
                     ('box_w', 0.8, 'staff spacing: half its width', UNMEASURED),
                     ('nothing', 0.1, 'square staff spacing of ink in the box', UNMEASURED),
                     ('head_w', 0.6, 'staff spacing: half the width of a head', UNMEASURED),
                     ('head_h', 0.5, 'staff spacing: half its height; and how far a white hole may stand from its centre', UNMEASURED),
                     ('corners', 0.15, 'share of ink: corners over sides', UNMEASURED),
                     ('corner', 0.3, 'share of ink in each corner; and staff spacing, the side of a hole', UNMEASURED),
                     ('neighbours', 4, 'pixels around one, for white shut in', CONVENTION)],
         reads=['gray'], used_by=['cross-heads', 'keyboard-no-cross', 'second-reading'])
detector('dots', 'page_image.dot_seen', 'whether a dot stands right of a notehead: a small round blob free of the staff lines',
         thresholds=[GREY, ('from', 0.6, 'staff spacing right of the head', UNMEASURED), ('to', 2.0, 'staff spacing right of the head', UNMEASURED),
                     ('height', 0.8, 'staff spacing above and below the head', UNMEASURED),
                     ('lines_reach', 3, 'staff spacing either side to tell the staff lines', UNMEASURED),
                     ('lines', 0.75, 'width a staff line inks', UNMEASURED),
                     ('w_min', 0.15, 'staff spacing', UNMEASURED), ('h_min', 0.12, 'staff spacing', UNMEASURED),
                     ('size_max', 0.55, 'staff spacing, width and height', UNMEASURED), ('fill', 0.5, 'the box of the blob', UNMEASURED),
                     ('neighbours', 8, 'pixels around one', CONVENTION)],
         reads=['gray'], used_by=['undot'])
detector('octave-clef', 'page_image.eight_under_clef', 'whether an 8 hangs under the clef of a staff: where the ink under the clef ends',
         thresholds=[GREY, ('EIGHT_from', 2.3, 'staff spacing under the bottom line', UNMEASURED),
                     ('EIGHT_to', 3.25, 'staff spacing under the bottom line', UNMEASURED),
                     ('top', 0.5, 'staff spacing under the bottom line the window begins; and half a row in the depth', UNMEASURED),
                     ('bottom', 4.5, 'staff spacing under the bottom line it ends', UNMEASURED),
                     ('left', 0.7, 'staff spacing right of where the staff begins', UNMEASURED),
                     ('right', 3.2, 'staff spacing right of where it begins', UNMEASURED),
                     ('runs_on', 0.9, 'height of the window: a column inked so far down is a line that runs on', UNMEASURED),
                     ('gap', 0.3, 'staff spacing of white that ends the ink', UNMEASURED)],
         reads=['gray', 'staves'], used_by=['octave-clef-image'])
detector('repeat-sign', 'page_image.repeat_glyph', "whether a bar holds nothing but the sign 'repeat the bar before': one slanted stroke, a dot either side",
         thresholds=[GREY, ('pad', 0.6, 'staff spacing in from the bar lines', UNMEASURED),
                     ('narrow', 3, 'staff spacing: a narrower bar holds no sign; the height of a bar line; the thirds of the bar', UNMEASURED),
                     ('lines', 0.3, 'width a staff line inks', UNMEASURED),
                     ('join', 2, 'pixels over the thickness of a line, to join what it cut; staff spacing at the edge', UNMEASURED),
                     ('edge', 0.12, 'width of the bar at either edge', UNMEASURED),
                     ('speck', 0.15, 'staff spacing: the side of the least blob', UNMEASURED), ('low', 0.2, 'staff spacing: the least height', UNMEASURED),
                     ('bar_line', 0.4, 'staff spacing: the widest bar line', UNMEASURED),
                     ('stroke_h', 1.2, 'staff spacing: the least height of the stroke', UNMEASURED), ('stroke_h_max', 3.2, 'staff spacing', UNMEASURED),
                     ('stroke_w', 0.8, 'staff spacing: the least width of the stroke; the widest dot', UNMEASURED),
                     ('fill', 0.5, 'the box of the stroke', UNMEASURED), ('along', 0.35, 'the box: off the diagonal', UNMEASURED),
                     ('diagonal', 0.65, 'ink of the stroke along its diagonal', UNMEASURED),
                     ('SIGN_DOT_OUT', 1, 'width of the stroke: how far to either side of its middle a dot of the sign stands at most', 'set after looking at the 215 bars of 001-121 filled by the sign: the dots of the real ones stand 0.43 out at most; the 9 that were rests have no dot within both limits'),
                     ('SIGN_DOT_UP', 0.5, 'height of the stroke: how far above or below its middle', 'set after looking at the 215 bars of 001-121 filled by the sign: the dots of the real ones stand 0.41 up or down at most; the 9 that were rests have no dot within both limits'),
                     ('neighbours', 8, 'pixels around one', CONVENTION)],
         reads=['gray'], used_by=['repeat-sign'])
detector('repeat-dots', 'page_image.repeat_dots', 'the two dots of a repeat sign beside a bar line, and on which side of it they stand',
         thresholds=[GREY, ('high', 1.5, 'staff spacing above and below the staff', UNMEASURED), ('wide', 9, 'staff spacing either side of the line', UNMEASURED),
                     ('lines', 2.5, 'staff spacing: the least length of a staff line', UNMEASURED),
                     ('speck', 0.12, 'staff spacing: the side of what is taken off the blobs', UNMEASURED), ('speck_px', 2, 'pixels: its least side', UNMEASURED),
                     ('dot', 0.22, 'staff spacing: the least side of a dot', UNMEASURED), ('dot_max', 0.75, 'staff spacing: its largest side; and the least distance of the two', UNMEASURED),
                     ('fill', 0.55, 'the box of a dot', UNMEASURED), ('bar_line', 3.2, 'staff spacing: the least height of a bar line', UNMEASURED),
                     ('apart', 1.25, 'staff spacing: the largest distance of the two dots', UNMEASURED), ('over', 0.2, 'staff spacing sideways', UNMEASURED),
                     ('middle', 0.45, 'staff spacing off the middle of the staff; and left of the dots, from where no head may stand (to one spacing)', UNMEASURED), ('near', 2, 'staff spacing from where the line was read', DOTS_SET),
                     ('beside', 0.3, 'staff spacing from the dots to their line (one at most); and above and below them, where a head is looked for', UNMEASURED),
                     ('neighbours', 8, 'pixels around one', CONVENTION)],
         reads=['gray'], used_by=['repeat-other-side', 'repeat-end-unseen'])
detector('tie-arrives', 'page_image.tie_arrives', 'whether a curve arrives at a notehead from the left and ends there',
         thresholds=[GREY, ('back', 6, 'staff spacing left of the head, and either side to tell the lines', UNMEASURED),
                     ('ahead', 3, 'staff spacing right of the head', UNMEASURED),
                     ('high', 2, 'staff spacing above and below; the least room left of the head; pixels to join what a line cut', UNMEASURED),
                     ('lines', 0.6, 'width a staff line inks', UNMEASURED),
                     ('head_l', 0.7, 'staff spacing left of the head', UNMEASURED), ('head_r', 0.9, 'staff spacing right of it (its stem)', UNMEASURED),
                     ('arc_w', 1.2, 'staff spacing: the least width of the curve', UNMEASURED),
                     ('thin', 0.62, 'the box of the curve', UNMEASURED), ('arrives', 0.8, 'staff spacing short of the head', UNMEASURED),
                     ('leaves', 0.5, 'staff spacing: a curve right of the head that leaves it', UNMEASURED),
                     ('neighbours', 8, 'pixels around one', CONVENTION)],
         reads=['gray'], used_by=['page-tie', 'line-tie', 'tie-no-curve'])
detector('words-under', 'lyrics_detect.text_ink', 'the ink of the text lines under a staff, without what hangs from the staff (stems, flags, notes on ledger lines)',
         thresholds=[('to', 12, 'staff spacing under the staff', UNMEASURED),
                     ('next', 0.6, 'staff spacing above the next sung staff', UNMEASURED),
                     ('high_from', 0.35, 'staff spacing: the height of a letter', UNMEASURED), ('high_to', 2.4, 'staff spacing', UNMEASURED),
                     ('wide', 5, 'staff spacing', UNMEASURED), ('row', 0.004, 'width of the staff: the ink of a row of text', UNMEASURED), ('row_least', 3, 'pixels: the same', UNMEASURED),
                     ('part', 0.35, 'staff spacing without text between two lines', UNMEASURED),
                     ('line', 0.8, 'staff spacing: the least height of a text line', 'tried on scores, before this register was kept')],
         reads=['binary', 'staves'], used_by=['tie-no-curve'])
detector('ottava', 'page_image.ottava_marks', "the 8 of an '8va' / '8vb' outside the staves, and where its dashed line ends",
         thresholds=[('ink', 185, 'grey level (0 black, 255 white)', UNMEASURED),
                     ('h_min', 1.5, 'staff spacing: the least height of the 8', UNMEASURED), ('h_max', 2.6, 'staff spacing; and its widest, over its height', UNMEASURED),
                     ('w_min', 0.55, 'its height: the least width; the least height of its holes', UNMEASURED),
                     ('off_staff', 0.5, 'staff spacing outside the staves', UNMEASURED), ('hole', 0.12, 'staff spacing: the side of a hole; the width of a straight back', UNMEASURED),
                     ('holes', 2, 'holes of the 8; pixels the holes may overlap', 'the shape of an 8'), ('holes_max', 4, 'holes with letters joined', UNMEASURED),
                     ('apart', 0.45, 'its height: how far the holes may stand apart sideways', UNMEASURED),
                     ('w8', 0.8, 'its height: the width of the 8 itself; the share of its hull it fills', UNMEASURED),
                     ('round', 0.9, 'width of a hole: its least height', UNMEASURED), ('back', 0.75, 'rows of the 8 that begin at its left', UNMEASURED),
                     ('raised', 0.72, 'its height: where the letters after it end', UNMEASURED), ('after', 2.2, 'staff spacing after it', UNMEASURED),
                     ('band', 0.7, 'its height: the band the letters and dashes stand in', UNMEASURED),
                     ('wide', 0.95, 'its height: an 8 this wide has its letters joined', UNMEASURED),
                     ('dash', 1.6, 'staff spacing: the longest dash; its share of the middle dash', UNMEASURED),
                     ('small', 1.2, 'staff spacing: the widest letter', UNMEASURED), ('gap', 1.8, 'staff spacing between the 8 and its letters', UNMEASURED),
                     # its dashed line (dashed_line): measured where the rule moves notes, the 142 marks of 001-121
                     ('thick', 0.12, 'staff spacing: half the band a dash stands in', OTTAVA_SET), ('shortest', 0.25, 'staff spacing: the shortest dash', OTTAVA_SET),
                     ('clear', 0.45, 'staff spacing above and below a dash, clear of ink', OTTAVA_SET),
                     ('thin', 0.4, 'staff spacing: the tallest dash; the widest hook', OTTAVA_SET),
                     ('look', 14, 'staff spacing after the 8 where the row of its dashes is sought', OTTAVA_SET),
                     ('above', 0.3, 'staff spacing above the 8 where that row may be', OTTAVA_SET),
                     ('piece', 0.6, 'of the middle dash: the shortest dash (shorter: a stroke of the letters); staff spacing: the least height of a hook', OTTAVA_SET),
                     ('near', 3, 'staff spacing after the mark where its first dash stands', OTTAVA_SET),
                     ('blank', 2.5, 'staff spacing of nothing that ends the line', OTTAVA_SET)],
         reads=['gray', 'staves'], used_by=['ottava'])
BEFORE = 'written from how the sign is printed, but after 148 thick lines of 001-121 had been looked at, the 7 signs among them; then run once, and once more with the strip made wider: 7 signs of 7 found and nothing else; on scores not seen before 2 found, 5 other things taken for one'
detector('rest-sign', 'page_image.rest_signs', 'the signs for several bars of rest: a thick line along the middle of a staff with a short '
         'upright stroke at both ends, joined to nothing else',
         thresholds=[GREY,
                     ('strip', 2, 'staff spacing: how far past the staff is looked', 'changed once after a first run: without it 23 beams whose heads '
                      'stand outside the staff were taken for the sign'),
                     ('thick_from', 0.45, 'staff spacing', BEFORE), ('thick_to', 1.6, 'staff spacing', BEFORE),
                     ('thin', 3, 'pixels: the least height of an opening', CONVENTION),
                     ('long', 4, 'staff spacing', BEFORE), ('off_middle', 0.3, 'staff spacing', BEFORE),
                     ('no_line', 0.35, 'staff spacing: thicker than a staff line; how far the strokes reach past the middle', BEFORE),
                     ('ends_to', 2.5, 'staff spacing: the height of the strokes', BEFORE), ('end', 0.5, 'staff spacing: the width of an end', BEFORE),
                     ('past_line', 0.2, 'staff spacing: a stroke is higher than the line is thick', BEFORE),
                     ('connectivity', 8, 'neighbours', CONVENTION)],
         reads=['gray'], used_by=['rest-asked'])
detector('fermata', 'page_image.fermata_marks', 'fermatas outside the staves: a thin arc with a dot at its middle',
         thresholds=[('ink', 150, 'grey level (0 black, 255 white)', UNMEASURED),
                     ('dot', 0.2, 'staff spacing: the least side of the dot; how far apart its sides; and the arc width the dot may stand off its middle', UNMEASURED),
                     ('dot_max', 0.65, 'staff spacing', UNMEASURED), ('dot_fill', 0.6, 'the box of the dot', UNMEASURED),
                     ('arc_w', 1.3, 'staff spacing', UNMEASURED), ('arc_w_max', 3.5, 'staff spacing', UNMEASURED),
                     ('arc_h', 0.5, 'staff spacing; and the share of its box the arc inks at most', UNMEASURED), ('arc_h_max', 1.8, 'staff spacing', UNMEASURED),
                     ('flat', 1.4, 'its height: the least width', UNMEASURED),
                     ('off_staff', 0.3, 'staff spacing outside the staves; the margin kept clear', UNMEASURED),
                     ('ends', 6, 'width of the arc: its ends', UNMEASURED), ('middle', 2, 'pixels either side of the middle', UNMEASURED),
                     ('neighbours', 8, 'pixels around one', CONVENTION)],
         reads=['gray', 'staves'], used_by=['fermata-image'])


def check_detectors():
    """every image:<name> a rule names as evidence is a registered detector, and every rule a detector says it is
    used by names it"""
    for r in REGISTRY.values():
        unknown = [e for e in r.evidence if e.startswith('image:') and e[6:] not in DETECTORS]
        if unknown:
            raise ValueError(f'{r.name}: no such detector {unknown}')
    for d in DETECTORS.values():
        silent = [u for u in d.used_by if u in REGISTRY and 'image:' + d.name not in REGISTRY[u].evidence]
        if silent:
            raise ValueError(f'{d.name}: used by {silent}, whose evidence does not name it')


check_detectors()


VALUES = {(r.name, t[0]): t[1] for r in REGISTRY.values() for t in r.thresholds}
WORDS = {(r.name, w[0]): w[1] for r in REGISTRY.values() for w in r.words}
RULES = {r.name: r.why for r in REGISTRY.values()}      # name -> reason, as dev/ablate.py lists them


def not_in_use(env):
    """the rules left out: the ones registered as off that CSA_USE_RULES does not name, and the ones CSA_SKIP_RULES names"""
    skip, use = ({x for x in env.get(k, '').split(',') if x} for k in ('CSA_SKIP_RULES', 'CSA_USE_RULES'))
    assert skip | use <= set(REGISTRY), sorted((skip | use) - set(REGISTRY))
    return skip | {r.name for r in REGISTRY.values() if r.off} - use


SKIP = not_in_use(os.environ)


def value(name, threshold):
    """the number a rule uses, from its registration: the one place it is written"""
    return VALUES[name, threshold]


def words(name, which):
    """a list of words a rule looks for, from its registration: the one place it is written"""
    return WORDS[name, which]


def on(name):
    """is the rule in use? (every name asked for must be registered)"""
    assert name in REGISTRY, name
    return name not in SKIP


def informs(q):
    """whether a question (questions.py) only puts something to the user's notice: the rule it comes from says so"""
    return 'rule' in q and REGISTRY[q['rule']].informs
