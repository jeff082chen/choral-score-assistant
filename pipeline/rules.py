"""The rules of fuse.py, readings.py, corrections.py and arbitrate.py, registered by name (stage 2B), so that each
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
              And: image:<detector>, lyrics, time-signature, answers, model.
  makes       the kind of decision it makes: choice, length, layout, pitch, tie, mark, fill, octave
  departs     (only where it is so) how the code departs from the reason, and why it is left so for now
  follows     the rules that decide the same thing before it: it decides only where they did not, so that with one
              of them off it decides more (the decisions that then appear under its name are expected)
Where two readings of a bar differ and no rule decides between them (prefer-homr off), the reading that stands is
recorded under no-rule (pipeline/decisions.py): no registered rule, and nothing to switch off; the count of those
bars is the count of disagreements nothing here can settle.
A registration that lacks any of these, or names a kind not listed here, is refused when this module is loaded.
A rule that changes no bar of any score we can check is a rule to take out."""
import collections, os, re

UNMEASURED = 'UNMEASURED'
READS = {'audiveris', 'homr', 'adopted'}
WHERE = {'other-staves', 'other-systems', 'neighbour-bars'}         # where else it looks
FIELDS = {'clef', 'length', 'unpitched', 'extents', 'line', 'staff'}          # a value decided before it: the field of those decisions
EVIDENCE = WHERE | FIELDS | {'lyrics', 'time-signature', 'answers', 'model'}     # and image:<detector>
MAKES = {'choice', 'length', 'layout', 'pitch', 'tie', 'mark', 'fill', 'octave'}
Rule = collections.namedtuple('Rule', 'name why thresholds reads evidence makes departs follows')
REGISTRY = {}


def register(name, why, thresholds, reads, evidence, makes, departs=None, follows=()):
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
    if departs is not None and (not isinstance(departs, str) or not departs.strip()):
        raise ValueError(f'{name}: where the code departs from its reason, say how and why')
    if not set(follows) <= set(REGISTRY):
        raise ValueError(f'{name}: follows rules not registered before it: {sorted(set(follows) - set(REGISTRY))}')
    REGISTRY[name] = Rule(name, why, tuple(tuple(t) for t in thresholds), tuple(reads), tuple(evidence), makes, departs,
                          tuple(follows))


register('staff-from-engine',
         'a staff Audiveris measured where the image detector found none is added',
         thresholds=[('apart', 2.5, 'staff spacing', UNMEASURED)], reads=['audiveris'], evidence=['image:staves'], makes='layout')
register('join-groups',
         'two groups of staves with bar lines at the same places are one system',
         thresholds=[('same_x', 0.6, 'staff spacing', UNMEASURED), ('bar_lines', 3, 'bar lines in a group', UNMEASURED), ('count_apart', 0.5, 'bar lines of the smaller group (at least 1)', UNMEASURED), ('gap', 1.3, 'widest gap between staves inside a system', UNMEASURED)], reads=[], evidence=['image:barlines', 'image:staves'], makes='layout')
register('bar-count',
         'engines count the bars of a system differently: three staves of homr, or the image, decide',
         thresholds=[('independent_staves', 3, 'staves of the system that are no keyboard', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['image:barlines', 'other-staves', 'staff'], makes='layout')
register('image-bar-lines',
         "homr's bars are cut at the bar lines measured in the image when it shows as many",
         thresholds=[], reads=['audiveris', 'homr'], evidence=['image:barlines', 'staff'], makes='layout')
register('unread-system',
         'a system no engine read is kept as empty bars, so later bar numbers hold',
         thresholds=[], reads=[], evidence=['image:barlines', 'staff'], makes='layout')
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
         'a length unlike the usual one that one engine shows in one part only, with no time signature for it, gives way to the usual length',
         thresholds=[('parts', 2, 'parts of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-staves', 'time-signature', 'length'], makes='length', follows=['both-read-length', 'cut-to-metre'])
register('keyboard-no-cross',
         'the staves of a keyboard are not looked at for cross noteheads',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['image:cross-heads'], makes='mark')
register('cross-heads',
         "a bar whose noteheads are crosses (half its notes or more, two at least) is sounded without pitch; a bar with "
         "too few notes to judge goes with the bar before it (off: no bar is taken for one without pitch)",
         thresholds=[('heads', 2, 'cross noteheads in the bar', UNMEASURED), ('share', 0.5, 'notes of the bar', UNMEASURED),
                     ('notes', 2, 'notes of the bar to judge by', UNMEASURED)],
         reads=['homr'], evidence=['image:cross-heads', 'neighbour-bars'], makes='mark',
         follows=['keyboard-no-cross'])
register('usual-length',
         "the system's usual bar length holds wherever two staves show it",
         thresholds=[('staves', 2, 'staves of the system', UNMEASURED)], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='length')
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
register('clef-vote',
         'engines name different clefs: the clef the staff has in the other systems decides',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-systems'], makes='pitch')
register('second-reading',
         'a second Audiveris reading (straightened, cross heads) gives the bars it reads on better evidence',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['length', 'unpitched', 'clef', 'other-systems'], makes='choice')
register('length',
         'the one reading that fills the bar stands',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='choice')
register('rest-or-notes',
         'neither fills the bar: a whole-bar rest stands against notes that do not add up',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='choice', follows=['length'])
register('doubling',
         'the reading whose notes another staff has at the same moment stands',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='choice', follows=['length', 'rest-or-notes'])
register('fermata-vote',
         'a fermata fewer than half the staves show is dropped',
         thresholds=[('share', 0.5, 'staves of the system with a reading', UNMEASURED)], reads=['adopted'], evidence=['other-staves'], makes='mark')
register('silent-bar',
         'a bar of rests only is one rest of the whole bar',
         thresholds=[], reads=['adopted'], evidence=['length'], makes='fill')
register('tie-union',
         'where both engines read the same notes, a tie either saw is kept',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=['unpitched'], makes='tie')
register('slur-new-word',
         'a tie leading to a note with a new word under it is a slur',
         thresholds=[('centre', 0.5, 'staff spacing', UNMEASURED), ('before', 1.5, 'staff spacing', UNMEASURED), ('after', 2.5, 'staff spacing', UNMEASURED)], reads=['homr', 'adopted'], evidence=['lyrics', 'length', 'neighbour-bars', 'unpitched'], makes='tie')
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
         'notes under an 8va mark the image shows sound an octave higher (lower for a mark below the staff)',
         thresholds=[('reach', 1, 'staff spacing', UNMEASURED)], reads=['homr', 'adopted'], evidence=['image:ottava', 'unpitched', 'extents'], makes='octave')
register('line-tie',
         'a tie over a line break inside a page is found as one over a page break is (off: page breaks only)',
         thresholds=[], reads=['homr', 'adopted'], evidence=['image:tie-arrives', 'length', 'neighbour-bars', 'unpitched', 'extents', 'line'], makes='tie')
register('fermata-image',
         'a fermata the image shows and no engine read is set, also one over a bar line',
         thresholds=[('on_bar_line', 0.8, 'staff spacing', UNMEASURED), ('to_note', 1.5, 'staff spacing', UNMEASURED)], reads=['homr', 'adopted'], evidence=['image:fermata', 'extents'], makes='mark')
register('grace-both',
         'a grace note stands only where both engines read one before the same note',
         thresholds=[], reads=['audiveris', 'homr', 'adopted'], evidence=[], makes='mark')
register('rest-length',
         'a bar in which every part rests, in a system that shows no length, is as long as its time signature or its whole rests',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['other-systems', 'time-signature', 'length'], makes='length')
register('breve',
         'a whole note homr reads alone in a bar twice as long is a breve (homr knows no longer note than the whole note)',
         thresholds=[('whole', 4, 'quarters', 'convention: homr has no note longer than a whole note'), ('bar', 8, 'quarters', 'convention: a breve is two whole notes')], reads=['audiveris', 'homr'], evidence=['other-staves', 'length'], makes='length')
register('grace-seen',
         'on a sung staff, a grace note homr read stands where the local model sees one in the picture',
         thresholds=[], reads=['homr', 'adopted'], evidence=['model', 'unpitched'], makes='mark',
         departs="by its reason it asks about every grace note homr read; it asks only about those that stand for homr's "
                 "reading now (bars.current: the adopted events where they came from homr, so not those grace-both took "
                 "out). Reading homr's own would ask about 36 more in the scores we test on, which needs the real model and a check "
                 "page by page, and which staff a grace note belongs to is not settled yet: left to the recognition fixes. "
                 "Not asked either in a bar the model, having compared the two readings, gave to Audiveris: homr's reading "
                 "was turned down there, so no grace note is taken from it. The same reason holds for a bar the model, "
                 "having compared them, left with Audiveris; those are still asked about, only so that the questions stay "
                 "those of the baseline: whether they should not be is left to the recognition fixes, with the real model "
                 "and the pages")
register('model-choice',
         'on a sung staff, a bar the rules decided between two readings takes the one the local model picks in the picture',
         thresholds=[], reads=['audiveris', 'homr'], evidence=['model', 'length', 'extents'], makes='choice')
register('system-key',
         'a staff read with fewer signs in its key than most readings of its system have takes them',
         thresholds=[('votes', 3, 'key readings of the system', UNMEASURED), ('majority', 0.5, 'key readings of the system', UNMEASURED),
                            ('apart', 0.5, 'systems the staff has (a staff that differs this often is left alone)', UNMEASURED)], reads=['audiveris', 'homr', 'adopted'], evidence=['other-staves'], makes='pitch')
register('tied-pitch',
         'a note a tie leads to over a bar line keeps the accidental of the note it comes from',
         thresholds=[], reads=['adopted'], evidence=['length', 'neighbour-bars', 'line'], makes='pitch')
register('prefer-homr',
         "where no rule decides between two readings of a bar, homr's stands (off: Audiveris' stands)",
         thresholds=[], reads=['audiveris', 'homr'], evidence=['length'], makes='choice', follows=['length', 'rest-or-notes', 'doubling'])


VALUES = {(r.name, t[0]): t[1] for r in REGISTRY.values() for t in r.thresholds}
RULES = {r.name: r.why for r in REGISTRY.values()}      # name -> reason, as dev/ablate.py lists them
SKIP = {x for x in os.environ.get('CSA_SKIP_RULES', '').split(',') if x}


def value(name, threshold):
    """the number a rule uses, from its registration: the one place it is written"""
    return VALUES[name, threshold]


def on(name):
    """is the rule in use? (every name asked for must be registered)"""
    assert name in REGISTRY, name
    return name not in SKIP


assert SKIP <= set(REGISTRY), sorted(SKIP - set(REGISTRY))
