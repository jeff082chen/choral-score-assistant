"""General MIDI timbres by name: 'cello' or '42' -> 42. The names are the standard's own list (program = index)."""
import difflib, re

NAMES = '''acoustic grand piano|bright acoustic piano|electric grand piano|honky-tonk piano|electric piano 1|electric piano 2|harpsichord|clavinet|celesta|glockenspiel|music box|vibraphone|marimba|xylophone|tubular bells|dulcimer|drawbar organ|percussive organ|rock organ|church organ|reed organ|accordion|harmonica|tango accordion|acoustic guitar (nylon)|acoustic guitar (steel)|electric guitar (jazz)|electric guitar (clean)|electric guitar (muted)|overdriven guitar|distortion guitar|guitar harmonics|acoustic bass|electric bass (finger)|electric bass (pick)|fretless bass|slap bass 1|slap bass 2|synth bass 1|synth bass 2|violin|viola|cello|contrabass|tremolo strings|pizzicato strings|orchestral harp|timpani|string ensemble 1|string ensemble 2|synth strings 1|synth strings 2|choir aahs|voice oohs|synth voice|orchestra hit|trumpet|trombone|tuba|muted trumpet|french horn|brass section|synth brass 1|synth brass 2|soprano sax|alto sax|tenor sax|baritone sax|oboe|english horn|bassoon|clarinet|piccolo|flute|recorder|pan flute|blown bottle|shakuhachi|whistle|ocarina|lead 1 (square)|lead 2 (sawtooth)|lead 3 (calliope)|lead 4 (chiff)|lead 5 (charang)|lead 6 (voice)|lead 7 (fifths)|lead 8 (bass + lead)|pad 1 (new age)|pad 2 (warm)|pad 3 (polysynth)|pad 4 (choir)|pad 5 (bowed)|pad 6 (metallic)|pad 7 (halo)|pad 8 (sweep)|fx 1 (rain)|fx 2 (soundtrack)|fx 3 (crystal)|fx 4 (atmosphere)|fx 5 (brightness)|fx 6 (goblins)|fx 7 (echoes)|fx 8 (sci-fi)|sitar|banjo|shamisen|koto|kalimba|bagpipe|fiddle|shanai|tinkle bell|agogo|steel drums|woodblock|taiko drum|melodic tom|synth drum|reverse cymbal|guitar fret noise|breath noise|seashore|bird tweet|telephone ring|helicopter|applause|gunshot'''.split('|')
assert len(NAMES) == 128


def program(x):
    """a number 0-127, a name of the list, a beginning or part of one ('piano', 'organ', 'choir'), or a near miss"""
    s = str(x).strip().lower()
    if re.fullmatch(r'\d+', s) and int(s) < 128:
        return int(s)
    for test in (lambda n: n == s, lambda n: n.startswith(s), lambda n: s in re.split(r'[^a-z]+', n), lambda n: s in n):
        hit = [i for i, n in enumerate(NAMES) if test(n)]
        if hit:
            return hit[0]
    near = difflib.get_close_matches(s, NAMES, 1, 0.85)
    if near:
        return NAMES.index(near[0])
    raise ValueError(f'no General MIDI timbre "{x}" (a number 0-127 or a name such as: piano, church organ, cello, choir aahs, flute)')


def programs(spec):
    """'T2=cello,S=52' -> {'T2': 'cello', 'S': '52'} (what each is to sound as, as written)"""
    out = {}
    for item in filter(None, (spec or '').split(',')):
        k, _, v = item.partition('=')
        out[k.strip()] = v.strip()
    return out


# General MIDI percussion keys 35-81 (channel 10), the standard's own names
DRUMS = dict(zip(range(35, 82), '''acoustic bass drum|bass drum|side stick|acoustic snare|hand clap|electric snare|low floor tom|closed hi-hat|high floor tom|pedal hi-hat|low tom|open hi-hat|low-mid tom|hi-mid tom|crash cymbal|high tom|ride cymbal|chinese cymbal|ride bell|tambourine|splash cymbal|cowbell|crash cymbal 2|vibraslap|ride cymbal 2|hi bongo|low bongo|mute hi conga|open hi conga|low conga|high timbale|low timbale|high agogo|low agogo|cabasa|maracas|short whistle|long whistle|short guiro|long guiro|claves|hi wood block|low wood block|mute cuica|open cuica|mute triangle|open triangle'''.split('|')))
assert len(DRUMS) == 47
# instruments the standard does not name, by the key that sounds most like them: hand drums as congas, shaken
# gourds and rattles as a cabasa, struck wood as a wood block
KIN = {'low conga': 'djembe|tabor|bodhran|darbuka|doumbek|tumba|hand drum|frame drum|drum', 'cabasa': 'shekere|shaker|rattle|caxixi|egg',
       'hand clap': 'clap|claps|stomp|snap', 'snare': 'snare|side drum', 'wood block': 'woodblock|temple block|sticks', 'bass drum': 'kick|gran cassa'}


def drum(name, place=0):
    """General MIDI percussion key for a printed staff name ('Hand claps', 'Djembe', a key number, or a name of the
    list); a note printed above the line takes the higher of a low / hi pair. None if nothing fits."""
    s = str(name).strip().lower()
    if re.fullmatch(r'\d+', s) and 35 <= int(s) <= 81:
        return int(s)
    words = set(re.split(r'[^a-z]+', s))
    def find(term):
        hit = [k for k, n in DRUMS.items() if n == term] or [k for k, n in DRUMS.items() if term in n]
        return hit[0] if hit else None
    key = find(s) or next((find(w) for w in sorted(words, key=len, reverse=True) if len(w) > 3 and find(w)), None) \
        or next((find(k) for k, kin in KIN.items() if any(t in s for t in kin.split('|'))), None)
    if key and place > 0:
        low = DRUMS[key]
        for a, b in (('low ', 'hi '), ('low ', 'high '), ('low ', 'open hi ')):
            pair = [k for k, n in DRUMS.items() if n == low.replace(a, b, 1) and k != key]
            if a in low and pair:
                return pair[0]
    return key
