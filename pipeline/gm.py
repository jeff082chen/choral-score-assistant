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
    """'T2=cello,S=52' -> {'T2': 42, 'S': 52}"""
    out = {}
    for item in filter(None, (spec or '').split(',')):
        k, _, v = item.partition('=')
        out[k.strip()] = program(v)
    return out
