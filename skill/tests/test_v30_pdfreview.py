"""3.0.0-rc3 P0-07: the final-PDF review reads the delivered PDF back and compares it with lists rebuilt from the
reviewed data. A synthetic page (one staff, a note and a two-note chord, two lyric syllables) is annotated by hand
the way overlay.py would; each negative control breaks one thing and must be caught as its own class.
Fail-first: 3.0.0-rc2 has no pdfreview module (and overlay.py never read its own output back)."""
import json, os, subprocess, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)

W_PT, H_PT, DPI = 595.2, 842.4, 150
K = 72.0 / DPI                      # PDF points per page pixel
STYLE = dict(color=[0.0, 0.33, 0.85], color2=[0.78, 0.30, 0.0], size=6.6, acc_size=8.2, min_size=5.0,
             ipa_color=[0.55, 0.0, 0.45], ipa_size=6.0, translation_color=[0.0, 0.45, 0.25], translation_size=6.4)
NAMING = dict(system='letter', accidentals='unicode', octave=False)
LINES = [400, 410, 420, 430, 440]   # staff lines (px), d = 10 px
DJB = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
DJ = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont('TLBL', DJB))
    pdfmetrics.registerFont(TTFont('TIPA', DJ))


def make_source(path):
    """a staff, an E4 at x=300 and a G4+B4 chord at x=500, lyric syllables 'la' / 'lo' under them"""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(path, pagesize=(W_PT, H_PT))
    c.setLineWidth(0.6)
    for y in LINES:
        c.line(100 * K, H_PT - y * K, 1100 * K, H_PT - y * K)
    for x, y in ((300, 445), (500, 435), (500, 425)):
        c.ellipse((x - 6) * K, H_PT - (y + 4) * K, (x + 6) * K, H_PT - (y - 4) * K, fill=1)
    c.setFont('Times-Roman', 10)
    c.drawString(292 * K, H_PT - 500 * K, 'la')
    c.drawString(492 * K, H_PT - 500 * K, 'lo')
    c.showPage(); c.save()


def score():
    def note(i, step, octv, x, y, eid):
        return dict(id=f'{eid}.n{i}', step=step, alter=0, octave=octv, src=dict(page=1, bbox=[x - 6, y - 4, 12, 8]))
    e1 = dict(id='P1.m0.s1.v1.o0', part='P1', measure=0, staff=1, voice=1, onset='0', dur='1', rest=False, grace=False,
              notes=[note(0, 'E', 4, 300, 445, 'P1.m0.s1.v1.o0')])
    e2 = dict(id='P1.m0.s1.v1.o1', part='P1', measure=0, staff=1, voice=1, onset='1', dur='1', rest=False, grace=False,
              notes=[note(0, 'B', 4, 500, 425, 'P1.m0.s1.v1.o1'), note(1, 'G', 4, 500, 435, 'P1.m0.s1.v1.o1')])
    lines = [[[100, y], [1100, y]] for y in LINES]
    return dict(parts=[dict(id='P1', name='Soprano', staves=1)], measures=[dict(number='1', length='4')],
                events=[e1, e2], attrs=[], meta={},
                layout=dict(staves=[dict(page=1, part='P1', staff=1, left=100, right=1100, lines=lines)]))


def lyrics():
    return {'P1|1|s0': dict(page=1, s=10, syllables=[dict(text='la', ipa='lɑ', x=298, bar=1),
                                                    dict(text='lo', ipa='loʊ', x=498, bar=1)])}


def good_items():
    """(kind, text, X, baseline Y, size, colour) - what overlay.py would draw"""
    c1, ci = STYLE['color'], STYLE['ipa_color']
    return [('l', 'E', 296, 388, 6.6, c1),
            ('l', 'B', 496, 378, 6.6, c1), ('l', 'G', 496, 391, 6.6, c1),
            ('i', 'lɑ', 294, 520, 6.0, ci), ('i', 'loʊ', 492, 520, 6.0, ci)]


def make_out(src, out, items):
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader, PdfWriter
    _fonts()
    tmp = out + '.ov'
    c = canvas.Canvas(tmp, pagesize=(W_PT, H_PT))
    for kind, text, X, Y, size, col in items:
        c.setFillColorRGB(*col)
        c.setFont('TLBL' if kind == 'l' else 'TIPA', size)
        c.drawString(X * K, H_PT - Y * K, text)
    c.showPage(); c.save()
    r = PdfReader(src); w = PdfWriter()
    pg = r.pages[0]; pg.merge_page(PdfReader(tmp).pages[0]); w.add_page(pg)
    with open(out, 'wb') as f:
        w.write(f)


@pytest.fixture
def setup(tmp_path):
    root = tmp_path
    (root / 'work' / 'pages').mkdir(parents=True)
    src = str(root / 'score.pdf')
    make_source(src)
    subprocess.run(['pdftoppm', '-f', '1', '-l', '1', '-singlefile', '-r', str(DPI), '-gray', '-png', src,
                    str(root / 'work' / 'pages' / 'p-001')], check=True)
    from PIL import Image
    w_px = Image.open(root / 'work' / 'pages' / 'p-001.png').size[0]
    json.dump({'1': dict(crop=[0, 0, W_PT, H_PT], rotate=0, img_w=w_px), '_pdf': dict(sha='x')},
              open(root / 'work' / 'page_info.json', 'w'))
    job = dict(pdf=src, work=str(root / 'work'), naming=NAMING, ties='first', style=STYLE, _path=str(root / 'job.json'))
    man = dict(source_pages='all', layers=dict(labels=True, ipa=True, translation=False), parts=['P1'],
               measures='all', naming=NAMING, ties='first')
    return root, src, job, man


def run(setup, items):
    import pdfreview as PR
    root, src, job, man = setup
    out = str(root / 'out.pdf')
    make_out(src, out, items)
    return PR.review(job, out, man, score(), lyrics(), None)


def test_correct_copy_passes(setup):
    rep = run(setup, good_items())
    assert rep['ok'], rep['problems']
    assert rep['stats']['labels_found'] == 3 and rep['stats']['ipa_expected'] == 2


def test_removed_label_is_missing(setup):
    rep = run(setup, [it for it in good_items() if it[1] != 'G'])
    assert rep['classes'] == {'missing_label': 1}, rep['problems']


def test_wrong_name_is_caught(setup):
    items = [it if it[1] != 'E' else ('l', 'F', 296, 388, 6.6, STYLE['color']) for it in good_items()]
    rep = run(setup, items)
    assert rep['classes'] == {'wrong_name': 1}, rep['problems']
    assert rep['problems'][0]['expected'] == 'E' and rep['problems'][0]['found'] == 'F'


def test_extra_label_is_spurious(setup):
    rep = run(setup, good_items() + [('l', 'C', 800, 388, 6.6, STYLE['color'])])
    assert rep['classes'] == {'spurious_label': 1}, rep['problems']


def test_wrong_voice_colour(setup):
    items = [it if it[1] != 'E' else ('l', 'E', 296, 388, 6.6, STYLE['color2']) for it in good_items()]
    rep = run(setup, items)
    assert rep['classes'] == {'voice_colour': 1}, rep['problems']


def test_chord_column_order(setup):
    c1 = STYLE['color']
    items = [it for it in good_items() if it[1] not in 'BG'] + [('l', 'G', 496, 378, 6.6, c1), ('l', 'B', 496, 391, 6.6, c1)]
    rep = run(setup, items)
    assert rep['classes'] == {'chord_order': 1}, rep['problems']


def test_label_far_from_its_chord_is_ambiguous(setup, monkeypatch):
    """the E label sits nearer the next chord than its own note: a reader attaches it to the wrong notes"""
    import pdfreview as PR
    monkeypatch.setattr(PR, 'DX_MAX', 20.0)          # (the synthetic chords are far apart)
    items = [it if it[1] != 'E' else ('l', 'E', 420, 388, 6.6, STYLE['color']) for it in good_items()]
    rep = run(setup, items)
    assert rep['classes'] == {'ambiguous': 1}, rep['problems']


def test_label_far_away_blocks(setup):
    """beyond the matching distance the name counts as missing at its note and spurious where it stands"""
    items = [it if it[1] != 'E' else ('l', 'E', 900, 388, 6.6, STYLE['color']) for it in good_items()]
    rep = run(setup, items)
    assert rep['classes'] == {'missing_label': 1, 'spurious_label': 1}, rep['problems']


def test_label_on_ink(setup):
    items = [it if it[1] != 'E' else ('l', 'E', 296, 442, 6.6, STYLE['color']) for it in good_items()]
    rep = run(setup, items)
    assert 'ink' in rep['classes'], rep['problems']


def test_collision_between_texts(setup):
    rep = run(setup, good_items() + [('i', 'xx', 494, 390, 6.0, STYLE['ipa_color'])])
    assert 'collision' in rep['classes'], rep['problems']


def test_small_font(setup):
    items = [it if it[1] != 'E' else ('l', 'E', 296, 388, 4.0, STYLE['color']) for it in good_items()]
    rep = run(setup, items)
    assert rep['classes'] == {'small_font': 1}, rep['problems']


def test_missing_ipa_and_footnote(setup):
    items = [it for it in good_items() if it[1] != 'loʊ']
    rep = run(setup, items)
    assert rep['classes'] == {'missing_ipa': 1}, rep['problems']
    # the same IPA in the page footnote, naming bar and syllable, is complete
    rep = run(setup, items + [('i', 'IPA m.1 S lo [loʊ]', 150, 1700, 5.4, STYLE['ipa_color'])])
    assert rep['ok'], rep['problems']


def test_wrong_ipa_text_is_caught(setup):
    items = [it if it[1] != 'lɑ' else ('i', 'lə', 294, 520, 6.0, STYLE['ipa_color']) for it in good_items()]
    rep = run(setup, items)
    assert rep['classes'] == {'missing_ipa': 1, 'spurious_ipa': 1}, rep['problems']


def test_overlay_reads_its_output_back():
    """overlay.py runs the review on the candidate before the release and blocks on problems"""
    src = open(os.path.join(SCRIPTS, 'overlay.py')).read()
    assert 'PRV.review(job, cand' in src and "E_PDF_REVIEW" in src


def test_gloss_without_room_stays_in_the_file():
    """--glosses fit: a gloss with no room goes to the page footnote, then to appendix pages of the same file -
    rc2 announced them as 'in the appendix' while guide.pdf carried other wording"""
    src = open(os.path.join(SCRIPTS, 'overlay.py')).read()
    assert '_gloss_appendix(w, deferred' in src and "margin_tr.setdefault(p, [])" in src


def test_footnote_part_names_are_unique():
    """visual review (rc3): the Baritone copy's footnotes said "B", the Bass abbreviation"""
    import overlay as O
    ab = O.part_abbrs([dict(id='P1', name='Soprano'), dict(id='P4', name='Baritone'), dict(id='P5', name='Bass'),
                       dict(id='P8', name='Bass 2')])
    assert ab == {'P1': 'S', 'P4': 'Bar', 'P5': 'B', 'P8': 'B2'}
    assert len(set(O.part_abbrs([dict(id='a', name='Bass'), dict(id='b', name='Basset horn')]).values())) == 2


def test_visual_record_is_bound_to_the_pdf(setup):
    """a visual review recorded on images of another PDF version is refused; status needs every content page"""
    import pdfreview as PR
    root, src, job, man = setup
    out = str(root / 'out.pdf')
    make_out(src, out, good_items())
    jp = root / 'job.json'
    json.dump(dict(pdf=src, work=str(root / 'work'), naming=NAMING, ties='first', style=STYLE), open(jp, 'w'))
    json.dump(dict(man, score=None), open(root / 'out.manifest.json', 'w'))
    cmd = [sys.executable, os.path.join(SCRIPTS, 'pdfreview.py')]
    r = subprocess.run(cmd + ['status', str(jp), out], capture_output=True, text=True)
    assert r.returncode == 1
    subprocess.run(cmd + ['tiles', str(jp), out], check=True, capture_output=True)
    make_out(src, out, good_items()[:-1])                        # the PDF changes after the images were made
    r = subprocess.run(cmd + ['visual', str(jp), out, '--pages', '1', '--reviewer', 't'], capture_output=True, text=True)
    assert r.returncode != 0 and 'not rendered from this PDF' in r.stderr
