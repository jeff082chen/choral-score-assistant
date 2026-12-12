"""A small MusicXML reader that keeps what the pipeline needs: notes with onset and duration inside their measure,
ties, fermatas, clefs, repeats, system breaks, and the image position homr writes next to each note."""
import re, zipfile
import xml.etree.ElementTree as ET
from fractions import Fraction as F


def load(path):
    if path.endswith('.mxl'):
        z = zipfile.ZipFile(path)
        name = next(n for n in z.namelist() if n.endswith('.xml') and not n.startswith('META-INF'))
        data = z.read(name)
    else:
        data = open(path, 'rb').read()
    return ET.fromstring(data, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))


def read(path):
    """-> [part], part = dict(id, name, staves, measures=[measure]);
    measure = dict(new_system, events, length, repeat_start, repeat_end, endings, time, key, clefs, tempo,
                   again: the bar holds a 'repeat the bar before' sign)
    event = dict(onset, dur, pitches [(step, alter, octave)], rest, ties [bool per pitch], fermata, staff, voice,
            grace [pitches of the grace notes before it, when there are any],
                 pos (x, y) | None, whole_rest)"""
    root = load(path)
    names = {sp.get('id'): (sp.findtext('part-name') or '') for sp in root.iter('score-part')}
    parts = []
    for part in root.findall('part'):
        div = 1
        clefs, key, time = {}, 0, None
        staves = 1
        measures = []
        again = False                    # inside a 'repeat the bar before' passage (measure-repeat start .. stop)
        for m in part.findall('measure'):
            for mr in m.iter('measure-repeat'):
                again = mr.get('type') == 'start'
            pr = m.find('print')
            mm = dict(new_system=pr is not None and (pr.get('new-system') == 'yes' or pr.get('new-page') == 'yes'),
                      events=[], repeat_start=False, repeat_end=False, endings=[], tempo=None, number=m.get('number'))
            t = F(0); last_onset = F(0); tmax = F(0)
            grace = []
            for el in m:
                tag = el.tag
                if tag is ET.Comment:
                    continue
                if tag == 'attributes':
                    if el.findtext('divisions'):
                        # Audiveris writes 0 for a fragment that holds nothing but whole-bar rests: no new unit is told
                        div = int(el.findtext('divisions')) or div
                    if el.findtext('staves'):
                        staves = int(el.findtext('staves'))
                    for c in el.findall('clef'):
                        clefs[c.get('number') or '1'] = (c.findtext('sign'), int(c.findtext('line') or 0),
                                                         int(c.findtext('clef-octave-change') or 0))
                    if el.find('key/fifths') is not None:
                        key = int(el.findtext('key/fifths'))
                    if el.find('time/beats') is not None:
                        try:
                            time = (int(el.findtext('time/beats')), int(el.findtext('time/beat-type')))
                        except ValueError:
                            pass
                elif tag == 'backup':
                    t -= F(int(el.findtext('duration')), div)
                elif tag == 'forward':
                    t += F(int(el.findtext('duration')), div); tmax = max(tmax, t)
                elif tag == 'barline':
                    rp = el.find('repeat')
                    if rp is not None:
                        mm['repeat_start' if rp.get('direction') == 'forward' else 'repeat_end'] = True
                    en = el.find('ending')
                    if en is not None:
                        mm['endings'].append((en.get('number'), en.get('type')))
                elif tag == 'direction':
                    snd = el.find('sound')
                    if snd is not None and snd.get('tempo'):
                        mm['tempo'] = float(snd.get('tempo'))
                    pm = el.find('direction-type/metronome/per-minute')
                    if pm is not None and re.match(r'\d+', pm.text or ''):
                        mm['tempo'] = float(re.match(r'\d+', pm.text).group())
                elif tag == 'note':
                    if el.find('grace') is not None:       # a grace note has no time of its own: kept for the note after it
                        g = el.find('pitch')
                        if g is not None:
                            grace.append((g.findtext('step'), int(float(g.findtext('alter') or 0)), int(g.findtext('octave'))))
                        continue
                    d = F(int(el.findtext('duration') or 0), div)
                    chord = el.find('chord') is not None
                    pos = None
                    for c in el:
                        if c.tag is ET.Comment and 'imgpos' in (c.text or ''):
                            a, b = re.findall(r'-?\d+', c.text)[:2]; pos = (int(a), int(b))
                    p = el.find('pitch')
                    rest = el.find('rest')
                    tie = any(x.get('type') == 'start' for x in el.findall('tie'))
                    ferm = el.find('notations/fermata') is not None
                    onset = last_onset if chord else t
                    if chord and mm['events'] and not mm['events'][-1]['rest'] and p is not None:
                        ev = mm['events'][-1]
                        ev['pitches'].append((p.findtext('step'), int(float(p.findtext('alter') or 0)), int(p.findtext('octave'))))
                        ev['ties'].append(tie); ev['fermata'] = ev['fermata'] or ferm
                        continue
                    ev = dict(onset=onset, dur=d, rest=rest is not None, pitches=[], ties=[], fermata=ferm,
                              staff=el.findtext('staff') or '1', voice=el.findtext('voice') or '1', pos=pos,
                              whole_rest=rest is not None and (rest.get('measure') == 'yes' or el.findtext('type') in (None, 'whole')))
                    ly = el.findtext('lyric/text')
                    if ly:
                        ev['lyric'] = ly          # only reviewed references carry lyrics; the OMR engines are run without
                    if p is not None:
                        ev['pitches'].append((p.findtext('step'), int(float(p.findtext('alter') or 0)), int(p.findtext('octave'))))
                        ev['ties'].append(tie)
                    elif rest is None:
                        continue          # unpitched
                    if grace:
                        if p is not None:
                            ev['grace'] = grace
                        grace = []
                    mm['events'].append(ev)
                    last_onset = t
                    t += d; tmax = max(tmax, t)
            mm['length'] = tmax
            mm['again'] = again
            mm['time'], mm['key'], mm['clefs'] = time, key, dict(clefs)
            measures.append(mm)
        parts.append(dict(id=part.get('id'), name=names.get(part.get('id'), ''), staves=staves, measures=measures))
    return parts
