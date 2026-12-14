"""The rules of fuse.py, readings.py and corrections.py by name, so that each can be left out and what it is worth
can be measured (dev/ablate.py):

    CSA_SKIP_RULES=doubling,undot python pipeline/fuse.py JOB.json --out /tmp/without.json

A rule that changes no bar of any score we can check is a rule to take out."""
import os

RULES = {
    # the layout of a page (fuse.fuse_page)
    'staff-from-engine': 'a staff Audiveris measured where the image detector found none is added',
    'join-groups': 'two groups of staves with bar lines at the same places are one system',
    'bar-count': 'engines count the bars of a system differently: three staves of homr, or the image, decide',
    'image-bar-lines': "homr's bars are cut at the bar lines measured in the image when it shows as many",
    'unread-system': 'a system no engine read is kept as empty bars, so later bar numbers hold',
    'repeat-sign': "a bar holding only the sign 'repeat the bar before' plays the bar before it",
    'off-grid-length': 'a reading that fills a bar to a third or a fifth of a beat has no vote on the length of the bar',
    'out-of-scale-length': "a length more than three times the system's usual one has no vote",
    'usual-carried': 'a system in which no two bars have the same length has the usual length of the system before',
    'usual-tie': "among lengths equally many bars of a system have, the usual length of the system before is the system's",
    'both-read-length': 'a bar has the length both engines read a part with, where neither the usual length nor the counted one is read so',
    'cut-to-metre': 'a bar Audiveris alone shows at the usual length, where homr reads three parts longer, has the length homr reads',
    'single-reading-length': 'a length unlike the usual one that one engine shows in one part only, with no time signature for it, gives way to the usual length',
    'usual-length': "the system's usual bar length holds wherever two staves show it",
    'homr-silent': 'a bar homr left empty is no reading of homr, not a reading of silence (the bar stays unsure)',
    'undot': 'a homr bar that overfills by the dots the image does not show is read without them',
    'tenor-octave': 'a tenor on a treble staff sounds an octave lower, whether or not the 8 was read',
    'octave-clef-image': 'a voice whose staves nearly all show an 8 hanging under the treble clef sounds an octave lower',
    'clef-vote': 'engines name different clefs: the clef the staff has in the other systems decides',
    'second-reading': "a second Audiveris reading (straightened, cross heads) gives the bars it reads on better evidence",
    # which reading stands (fuse.decide)
    'length': 'the one reading that fills the bar stands',
    'rest-or-notes': 'neither fills the bar: a whole-bar rest stands against notes that do not add up',
    'doubling': "the reading whose notes another staff has at the same moment stands",
    # after the choice (corrections.py)
    'fermata-vote': 'a fermata fewer than half the staves show is dropped',
    'silent-bar': 'a bar of rests only is one rest of the whole bar',
    'tie-union': 'where both engines read the same notes, a tie either saw is kept',
    'slur-new-word': 'a tie leading to a note with a new word under it is a slur',
    'chord-tie': 'a chord tied in part to the same chord is tied whole',
    'page-tie': 'a curve arriving at the first note of a page from the same pitch before it is a tie',
    'voice-lines': 'what reaches over a line break follows the voice, not the position of the staff (off: by position)',
    'ottava': 'notes under an 8va mark the image shows sound an octave higher (lower for a mark below the staff)',
    'line-tie': 'a tie over a line break inside a page is found as one over a page break is (off: page breaks only)',
    'fermata-image': 'a fermata the image shows and no engine read is set, also one over a bar line',
    'grace-both': 'a grace note stands only where both engines read one before the same note',
    'rest-length': 'a bar in which every part rests, in a system that shows no length, is as long as its time signature or its whole rests',
    'breve': 'a whole note homr reads alone in a bar twice as long is a breve (homr knows no longer note than the whole note)',
    'grace-seen': 'on a sung staff, a grace note homr read stands where the local model sees one in the picture',
    'system-key': 'a staff read with fewer signs in its key than most readings of its system have takes them',
    'tied-pitch': 'a note a tie leads to over a bar line keeps the accidental of the note it comes from',
}

SKIP = {x for x in os.environ.get('CSA_SKIP_RULES', '').split(',') if x}


def on(name):
    """is the rule in use? (every name asked for must be listed in RULES)"""
    assert name in RULES, name
    return name not in SKIP


assert SKIP <= set(RULES) or not RULES, sorted(SKIP - set(RULES))
