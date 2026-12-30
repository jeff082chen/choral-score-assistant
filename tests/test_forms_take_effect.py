"""Every form of an answer that the page of questions and the instructions show does what it says: handed in on a drawn piece, without the model, the reply says something
changes, the steps after it can read all of what is kept, and the files that sound are other files than without it. (`S sings bars 7-9 only the last time` was
taken, the reply said so, and the files stayed as they were: what was kept for it was in no form the later steps read.)"""
import io, json, os, re, sys
from fractions import Fraction as F
import cv2, mido, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); PIPE = os.path.join(HERE, '..', 'pipeline'); sys.path[:0] = [PIPE, HERE]
import answer, answer_form, bar_counts, export, fuse, kept, lyric_text, places, playing_order, questions, voices as V  # noqa: E402
from test_keyboard_braced import word  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402

TOPS = (100, 180, 500, 580)         # two pages, two systems on each, a staff of S and one of T in each, four bars in a system: bars 1-16
ENDS = [X0, 325, 550, 775, X1]
SAME, KEYS = 'bar 12 note 3 T set E3', 'L1 p2 s1: piano, piano'
BOTH = 'S sings bars 3-4 only '

# a form as it is shown -> (what is handed in first, the same form with bars, pages and names of this piece)
SHOWN = {
    'L2: S+A, T+B, piano, piano': ('', 'L1: S+A, T+B'), 'L2 p8 s3: T, B, piano, piano': ('', 'L1 p2 s1: A, B'), 'pages 6-11 L2: T, B, piano, piano': ('', 'pages 1-2 L1: A, B'), 'L2: 1=S+A, 2=T+B': ('', 'L1: 1=S+A, 2=T+B'),
    'bar 29: T, B, piano, piano': ('', 'bar 3: A, B'), 'bar 29 from staff note 3: T, B, piano, piano': ('', 'bar 3 from staff note 3: A, B'), 'bar 51 swap B': ('', 'bar 3 swap S'), 'bar 51 from staff note 2 swap B': ('', 'bar 3 from staff note 2 swap S'),
    'page 8 system 2 staff 1 bars 56-57 are S Solo': ('', 'page 1 system 2 staff 1 bars 6-7 are S Solo'),
    'bar 12 note 3 A set G4': ('', 'bar 12 note 3 T set G4'), 'bar 12 note 3 A add E4': ('', 'bar 12 note 3 T add E4'), 'bar 12 note 3 A drop': ('', 'bar 12 note 3 T drop'), 'bar 12 note 3 A change E4 to G4': ('', 'bar 12 note 3 T change D3 to G3'), 'bar 12 note 3 A change E4 to G': ('', 'bar 12 note 3 T change D3 to G'), 'bar 12 note 3 A drop E4': ('', 'bar 12 note 3 T drop D3'), 'bar 12 beat 2.5 A insert E4 len 0.5': ('', 'bar 12 beat 2.5 T insert E4 len 0.5'),
    'bar 12 note 3 A tie': (SAME, 'bar 12 note 3 T tie'), 'bar 12 note 3 A untie': (SAME + '\nbar 12 note 3 T tie', 'bar 12 note 3 T untie'), 'bar 12 note 3 A tie E4': (SAME, 'bar 12 note 3 T tie E3'),
    'bar 12 note 3 A len 1.5': ('bar 12 note 4 T drop', 'bar 12 note 3 T len 1.5'), 'len dotted quarter': ('bar 12 note 4 T drop', 'bar 12 note 3 T len dotted quarter'),
    'bar 12 note 3 A E4 len 1.5': ('bar 12 note 4 T drop', 'bar 12 note 3 T D3 len 1.5'), 'bar 12 A lengths 1.5 0.5 1 1': ('', 'bar 12 T lengths 1.5 0.5 1 1'),
    'bar 12 note 3 right hand change E4 to G4': (KEYS, 'bar 12 note 3 right hand change D4 to A4'), 'left hand': (KEYS, 'bar 12 note 3 left hand set B3'),
    'bar 12 is 3 beats long': ('', 'bar 12 is 3 beats long'), 'bars 12-13, 20 are 2.5 beats long': ('', 'bars 12-13, 15 are 2.5 beats long'), 'bar 12 is 6 eighth notes long': ('', 'bar 12 is 6 eighth notes long'),
    'bar 12 is as long as read': ('bar 12 is 3 beats long', 'bar 12 is as long as read'),
    'page 8 system 2 staff 3 sounds an octave lower': ('', 'page 2 system 2 staff 1 sounds an octave lower'), 'sounds as written': ('page 2 system 2 staff 1 sounds an octave lower', 'page 2 system 2 staff 1 sounds as written'),
    'page 5 systems 1+2 are one system': ('', 'page 2 systems 1+2 are one system'), 'page 7 system 2 is two systems, the first has 4 staves': ('', 'page 2 system 2 is two systems, the first has 1 staff'),
    'page 7 systems 2+3 are one system': ('page 2 system 2 is two systems, the first has 1 staff', 'page 2 systems 2+3 are one system'),
    'repeat 113-120 x3': ('', 'repeat 3-6 x3'), 'after bar 72 go back to bar 10, stop at bar 49': ('', 'after bar 12 go back to bar 2, stop at bar 9'),
    'after bar 40 go back to bar 1, after bar 20 go to bar 41': ('', 'after bar 12 go back to bar 1, after bar 6 go to bar 13'), 'with repeats': ('repeat 3-6 x3\nafter bar 12 go back to bar 1', 'after bar 12 go back to bar 1, with repeats'),
    'after bar 72 no jump': ('after bar 12 go back to bar 1', 'after bar 12 no jump'), 'bars 36-45 are the first ending': ('repeat 1-6 x2', 'bars 5-6 are the first ending'),
    'bars 36-45 are no first ending': ('repeat 1-6 x2\nbars 5-6 are the first ending', 'bars 5-6 are no first ending'), 'leave out bars 6-7': ('', 'leave out bars 6-7'), 'do not leave out bars 6-7': ('leave out bars 6-7', 'do not leave out bars 6-7'),
    'S sings bars 7-9 only the 2nd time': ('repeat 3-6 x3', BOTH + 'the 2nd time'), 'the 1st and 3rd time': ('repeat 3-6 x3', BOTH + 'the 1st and 3rd time'), 'the last time': ('repeat 3-6 x3', BOTH + 'the last time'),
    'S sings bars 7-9 every time': ('repeat 3-6 x3\n' + BOTH + 'the last time', 'S sings bars 3-4 every time'),
    'before bar 20 rest 16 bars': ('', 'before bar 10 rest 16 bars'), 'after bar 20 rest 16 bars': ('', 'after bar 16 rest 16 bars'), 'bar 20 is 16 bars of rest': ('', 'bar 10 is 16 bars of rest'),
    'page 3 system 2 has 5 bars': ('', 'page 2 system 2 has 5 bars'), 'page 3 system 2 has as many bars as read': ('page 2 system 2 has 5 bars', 'page 2 system 2 has as many bars as read'),
    'bar 12 has no fermata': ('bar 12 beat 3 has a fermata', 'bar 12 has no fermata'), 'bars 12-13, 20 have no fermata': ('bar 12 beat 3 has a fermata', 'bars 11-12, 15 have no fermata'), 'bar 12 has a fermata on beat 3': ('', 'bar 12 has a fermata on beat 3'),
    'bar 12 beat 3 has a fermata': ('', 'bar 12 beat 3 has a fermata'), 'bar 12 beat 3 has no fermata': ('bar 12 beat 3 has a fermata', 'bar 12 beat 3 has no fermata'), 'bar 12 beat 3 S has a fermata': ('', 'bar 12 beat 3 S has a fermata'), 'bar 12 beat 3 S C4 has a fermata': ('', 'bar 12 beat 3 T D3 has a fermata'),
    'bar 12 fermatas as read': ('bar 12 beat 3 has a fermata', 'bar 12 fermatas as read'),
    'tempo half = 60': ('', 'tempo half = 60'), 'page 2 system 3 bar 1': ('', 'leave out page 2 system 2 bar 1'),
    # in the instructions only (docs/usage)
    'L3: Solo, S, A, T, B, piano, piano': ('', 'L1: Solo, B'), 'L2 p8 s3: T, B': ('', 'L1 p2 s1: A, B'), 'L2 p8 s3: 1=T, 2=B, 3=?, 4=piano': ('', 'L1 p2 s1: 1=A, 2=?'), 'L2: 1=S, 2=A, 3=?, 4=piano': ('', 'L1: 1=?, 2=piano'),
    'pages 6-11 L2: 1=T, 2=B, 3=?, 4=piano': ('', 'pages 1-1 L1: 1=A, 2=?'), 'bar 29: S, A, T, B, piano, piano': ('', 'bar 7: A, T'), 'bar 29 from staff note 3: …': ('', 'bar 7 note 3: A, T'), 'page 8 system 3 staff 2 is T': ('', 'page 1 system 2 staff 2 is B'), 'page 8 system 3 staff 2 is A Solo': ('', 'page 1 system 2 staff 2 is A Solo'), 'A solo': ('', 'page 1 system 2 staff 2 is A solo'), 'A 1': ('', 'page 1 system 2 staff 2 is A 1'), 'A div.': ('', 'page 1 system 2 staff 2 is A div.'),
    'bars 14-16 from note 2 are T+B': ('', 'page 2 system 2 staff 2 bars 14-16 from note 2 are T+B'), 'bar 12 note 3 A set G4 E4': ('', 'bar 12 note 3 T set G4 E4'), 'bar 12 swap A': ('', 'bar 3 swap S'), 'bars 12-13, 20 are 8 beats long': ('', 'bars 12-13, 15 are 8 beats long'),
    'repeat 1-45 x2': ('', 'repeat 1-6 x2'), 'leave out bars 6-7 and 27-28': ('', 'leave out bars 6-7 and 10-11'), 'tempo 72': ('', 'tempo 72')}
CHINESE = {
    '第 12 小節沒有延長記號': ('bar 12 beat 3 has a fermata', '第 12 小節沒有延長記號'), '第 12 小節第 3 拍有延長記號': ('', '第 12 小節第 3 拍有延長記號'), '第 12 小節第 3 拍 S 有延長記號': ('', '第 12 小節第 3 拍 S 有延長記號'), '第 12 小節第 3 拍 S C4 有延長記號': ('', '第 12 小節第 3 拍 T D3 有延長記號'),
    '第 12 小節第 3 拍沒有延長記號': ('bar 12 beat 3 has a fermata', '第 12 小節第 3 拍沒有延長記號'), '第 12 小節的延長記號照讀到的': ('bar 12 beat 3 has a fermata', '第 12 小節的延長記號照讀到的'),
    '第 12 小節第 3 個音 A 接連結線': (SAME, '第 12 小節第 3 個音 T 接連結線'), '第 12 小節第 3 個音 A 拿掉連結線': (SAME + '\nbar 12 note 3 T tie', '第 12 小節第 3 個音 T 拿掉連結線'),
    '第 12 小節第 3 個音 A 長度附點四分': ('bar 12 note 4 T drop', '第 12 小節第 3 個音 T 長度附點四分'), '第 12 小節 A 各音長度 1.5 0.5 1 1': ('', '第 12 小節 T 各音長度 1.5 0.5 1 1'),
    '第 12 小節第 3 個音右手把 E4 改成 G4': (KEYS, '第 12 小節第 3 個音右手把 D4 改成 A4'),
    '第 113-120 小節奏 3 次': ('', '第 3-6 小節奏 3 次'), '第 72 小節後回到第 10 小節，停在第 49 小節': ('', '第 12 小節後回到第 2 小節，停在第 9 小節'), '第 40 小節後回到第 1 小節，第 20 小節後跳到第 41 小節': ('', '第 12 小節後回到第 1 小節，第 6 小節後跳到第 13 小節'),
    '第 72 小節後不跳': ('after bar 12 go back to bar 1', '第 12 小節後不跳'), '第 36-45 小節是第一結尾': ('repeat 1-6 x2', '第 5-6 小節是第一結尾'), '略過第 6-7 小節': ('', '略過第 6-7 小節'), '不要略過第 6-7 小節': ('leave out bars 6-7', '不要略過第 6-7 小節'),
    '第 12 小節是 3 拍': ('', '第 12 小節是 3 拍'), '第 12 小節是 6 個八分音符長': ('', '第 12 小節是 6 個八分音符長'), '第 12 小節照讀到的長度': ('bar 12 is 3 beats long', '第 12 小節照讀到的長度'),
    '第 20 小節前休 16 小節': ('', '第 10 小節前休 16 小節'), '第 20 小節是 16 小節休止': ('', '第 10 小節是 16 小節休止'), 'S 第 7-9 小節只在第 2 次唱': ('repeat 3-6 x3', 'S 第 3-4 小節只在第 2 次唱'),
    '只在最後一次唱': ('repeat 3-6 x3', 'S 第 3-4 小節只在最後一次唱'), '第 12 小節 第 3 個音 A 加 E4': ('', '第 12 小節 第 3 個音 T 加 E4'), '第 12 小節第 3 個音 A 把 E4 改成 G4': ('', '第 12 小節第 3 個音 T 把 D3 改成 G3'), '第 12 小節第 3 個音 A 刪掉 E4': ('', '第 12 小節第 3 個音 T 刪掉 D3'), '第 14-16 小節從第 2 個音起是 T+B': ('', '第 2 頁第 2 系統第 2 行第 14-16 小節從第 2 個音起是 T+B'), '不是第一結尾': ('repeat 1-6 x2\nbars 5-6 are the first ending', '第 5-6 小節不是第一結尾'), '第 2 頁第 3 系統第 1 小節': ('', '略過第 2 頁第 2 系統第 1 小節'),
    '第 7 頁第 2 系統是兩個系統，上面的有 4 行': ('', '第 2 頁第 2 系統是兩個系統，上面的有 1 行'),
    '第 3 頁第 2 系統的小節數照讀到的': ('page 2 system 2 has 5 bars', '第 2 頁第 2 系統的小節數照讀到的'),
    '第 8 頁第 3 系統第 2 行是 A solo': ('', '第 1 頁第 2 系統第 2 行是 A solo'), '第 5 頁第 1、2 系統是同一個系統': ('', '第 2 頁第 1、2 系統是同一個系統'), '第 8 頁第 2 系統第 3 行低八度': ('', '第 2 頁第 2 系統第 1 行低八度'),
    '第 8 頁第 2 系統第 1 行第 56-57 小節是 S Solo': ('', '第 1 頁第 2 系統第 1 行第 6-7 小節是 S Solo')}


class Drawn:
    """the piece in a folder, and the steps on it"""
    def __init__(self, root, mp):
        self.root, self.job, self.mp, self.known = root, str(root / 'job.json'), mp, {}; work = root / 'work'; (work / 'pages').mkdir(parents=True); sts = [staff(t) for t in TOPS]; pages = (1, 2)
        for p in pages:
            cv2.imwrite(str(work / 'pages' / f'p-{p:03d}.png'), page(sts, [*ENDS[1:-1], X1 - 1]))
        for name, d in (('../job.json', dict(pdf='x.pdf', source=dict(kind='pdf'), work='work', pages='1-2')), ('staves.json', {str(p): sts for p in pages}), ('page_info.json', {str(p): dict(img_w=1200, img_h=800, dpi=72, rotate=0, pdf_sha='x') for p in pages})):
            (work / name).write_text(json.dumps(d))

        def read(job_work, p, staves):
            def ev(k, c, q):
                x = dict(note(ENDS[c] + 30 + 45 * q, (0, c + (p == 2 and k == 3 and c == 3 and q > 1))),        # the last staff: five bars where the one over it has four
                         onset=F(q), clef=['G', 2, 0], key=0, time=(4, 4), repeat=(0, 0), endings=[], staff=1, mlen=F(4))
                low = ('CDEF'[(c + q) % 4], 0, 4); return dict(x, pitches=[low] if k % 2 else [low, ('GABG'[(c + 2 * q) % 4], 0, 4)], ties=[False] * (2 - k % 2))
            def apart(k, c, q):         # the second beat of bar 9: the two notes of S are read as two of their own
                e = ev(k, c, q); return [dict(e, pitches=[x], ties=[False]) for x in e['pitches']] if (p, k, c, q) == (2, 0, 0, 1) else [e]
            return {k: dict(events=[e for c in range(4) for q in range(4) for e in apart(k, c, q)], clef=['G', 2, 0], kind=None) for k in range(4)}
        for name, f in (('read_homr', read), ('read_audiveris', lambda *a: {}), ('audiveris_staves', lambda *a: []), ('group_systems', lambda img, st: ([[0, 1], [2, 3]], img))):
            mp.setattr(fuse, name, f)
        mp.setattr(lyric_text, 'read', lambda *a, **k: {}); mp.setattr(V, 'ocr_words', lambda *a, **k: [word('la', t + 58, x) for t in TOPS for x in (200, 300, 400, 600)])
        mp.setattr(V, 'margin_name', lambda gray, st, *a: 'ST'[TOPS.index(st['lines'][0] if 'lines' in st else st['top']) % 2]); mp.setattr(answer.guide, 'ask', lambda *a, **k: pytest.fail('the model is asked'))

    def step(self, main, *more):
        self.mp.setattr(sys, 'argv', ['x', self.job, *more])
        try:
            main()
        except SystemExit as e:
            assert e.code in (0, 3), e.code

    def read(self):
        self.step(fuse.main); self.step(V.main); self.step(questions.main)

    def files(self):
        """the files that sound, as they are after the answers there are"""
        a = self.root / 'answers.json'; said = {k: v for k, v in (json.loads(a.read_text()) if a.exists() else {}).items() if k != 'said'}; key = json.dumps(said, sort_keys=True)
        self.read()         # also where the files are known: the next answer goes by what was read with this one
        if key not in self.known:
            tempo = (said.get('settings') or {}).get('tempo'); midi = self.root / 'out' / 'midi'
            for f in midi.glob('*') if midi.exists() else ():
                f.unlink()
            self.step(export.main, '--no-audio', '--tempo', str(tempo or 96)); self.known[key] = {f.name: f.read_bytes() for f in midi.iterdir()}
            lost = places.in_force(questions.load_answers(self.job), str(self.root / 'work'))[1]; others = {x.split('.')[0] for x in [*said.get('joins', ()), *said.get('cuts', ())]}
            assert all(re.search(r'\bpage (\d+)', x) and 'p' + re.search(r'\bpage (\d+)', x)[1] in others for x in lost.values()), (said, lost)          # only of systems that are others since
        return self.known[key]


@pytest.fixture(scope='module')
def drawn(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        yield Drawn(tmp_path_factory.mktemp('piece'), mp)


@pytest.mark.parametrize('shown', [*SHOWN, *CHINESE])
def test_what_is_taken_is_done(drawn, capsys, shown):
    first, line = {**SHOWN, **CHINESE}[shown]; (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
    if first:
        drawn.step(answer.main, first)
    before = drawn.files(); capsys.readouterr(); drawn.step(answer.main, line); told = capsys.readouterr().out
    assert 'NOT ' not in told and 'nothing' not in told.split('What this answer changes')[1].split('\n')[1], told
    assert questions.read_answers(drawn.job)[1] == []                                  # every later step reads it through this
    after = drawn.files(); assert after and after != before, told


TWO_THERE = 'the program had 2 separate notes there, B4 (1 quarter note) and D4 (1 quarter note): '
APART = {'set D4': ('D4 (1 quarter note) stays as read', [62]), 'set F4': ('none of them stays; F4 (1 quarter note) written there', [65]), 'add F4': ('B4 (1 quarter note) and D4 (1 quarter note) stay as read; F4 (1 quarter note) written there', [62, 65, 71]),
         'change B4 to F4': ('D4 (1 quarter note) stays as read; F4 (1 quarter note) written there', [62, 65]), 'drop B4': ('D4 (1 quarter note) stays as read', [62]), 'drop': ('none of them stays', []),
         '改成 D4': 'set D4', '改成 F4': 'set F4', '加 F4': 'add F4', '把 B4 改成 F4': 'change B4 to F4', '刪掉 B4': 'drop B4', '刪掉': 'drop'}


@pytest.mark.parametrize('what', APART)
def test_two_notes_read_apart_at_one_moment(drawn, capsys, what):
    """a note written there is there once, and the reply says how many the program had and which of them stays"""
    zh = isinstance(APART[what], str); told_, want = APART[APART[what]] if zh else APART[what]; (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); before = drawn.files(); capsys.readouterr()
    drawn.step(answer.main, f'第 9 小節第 2 個音 S {what}' if zh else f'bar 9 note 2 S {what}'); told = capsys.readouterr().out; assert 'NOT ' not in told and TWO_THERE + told_ in told, told
    after = drawn.files(); assert {k for k in after if after[k] != before[k]} >= {'S.mid', *(['all.mid'] if len(want) < 3 else [])} and after['T.mid'] == before['T.mid']
    m = mido.MidiFile(file=io.BytesIO(after['S.mid'])); t = 0; at = []
    for e in mido.merge_tracks(m.tracks):
        t += e.time
        if e.type == 'note_on' and e.velocity and t == (8 * 4 + 1) * m.ticks_per_beat:
            at.append(e.note)
    assert sorted(at) == want


@pytest.mark.parametrize('line', ['page 1 system 1 has 7 bars', '第 1 頁第 1 系統有 7 小節', 'page 1 system 1 has 7 bars\npage 2 system 2 has 5 bars', 'page 2 system 2 has 5 bars', 'page 2 system 2 has 5 bars\npage 1 systems 1+2 are one system'])
def test_what_the_reply_says_of_a_number_of_bars_is_what_comes_of_it(drawn, capsys, line):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); fused = lambda: {places.slot(s): s['ncol'] for s in json.loads((drawn.root / 'work' / 'fused.json').read_text())['systems']}
    was = fused(); capsys.readouterr(); drawn.step(answer.main, line); told = capsys.readouterr().out; drawn.read(); now = fused(); at = lambda slot: 'page {} system {}: '.format(slot[1], int(slot[-1]) + 1)
    assert not re.search(r'\d bars?, not \d', told)
    if 'are one system' in line:
        assert 'is not worked out here' in told and 'is counted' not in told and 'NOT USED' not in told; return
    for slot in was:
        said = [x.strip() for x in told.split('\n') if x.strip().startswith(at(slot)) and 'you say' not in x]
        if ('page 1' in line or '第 1 頁' in line) and slot == 'p1.s0':
            assert now[slot] == was[slot] == 4 and said == [at(slot) + 'NOT USED, no reading that can be taken has 7 bars there (Audiveris has none, homr 4, the bar lines counted in the picture 4). It stays at 4 bars, and the bars after it keep their numbers']
            assert 'page 1 system 1, number of bars: as read -> 7 (not used, see above)' in told
            why = re.search('no reading that can be taken has .*?\\)', said[0]).group(0); given = questions.load_answers(drawn.job)          # where the run stops for it, and the report: the same words
            for answered in (True, False):
                ok, text = kept.check(str(drawn.root), '1-2', given, answered=answered); text = '\n'.join(text) if isinstance(text, list) else text
                assert not ok and 'The number of bars you gave is NOT used for these systems:' in text and f'page 1 system 1 - {why}. It has 4 bars' in text and 'the systems they were given for are not the same' not in text
            assert kept.check(str(drawn.root), '1-2', given, go=True)[0]
            f = drawn.root / 'work' / kept.FILE; was_ = json.loads(f.read_text()); was_['places']['counts p1.s0']['at'] = {'p1.s0': dict(was_['shown']['p1.s0'], on_page=dict(was_['shown']['p1.s0']['on_page'], staves=[[900, 940], [960, 1000]]))}; was_['passed_over'] = was_['stopped'] = []; f.write_text(json.dumps(was_))          # given for other staves: that is another reason
            _, text = kept.check(str(drawn.root), '1-2', given, keep=False); text = text if isinstance(text, str) else '\n'.join(text); assert 'the systems they were given for are not the same' in text and 'The number of bars you gave' not in text
            (drawn.root / 'work' / kept.FILE).unlink()
            now_ = json.loads((drawn.root / 'work' / 'fused.json').read_text())['systems']; assert f'you said 7 bars, and {why}. It has 4 bars.' in bar_counts.reported(given['counts'], now_)[0]
        elif now[slot] != was[slot]:
            assert slot == 'p2.s1' and said[0].startswith(at(slot) + f'it has {now[slot]} bars now and had {was[slot]}') and '-> 5 (not used' not in told
        else:
            assert said == []
    assert ('is counted' in told) is False and ('the next one goes by the new list' in told) is (now != was)


def by_place(line):
    """the bars of a line named by page, system and bar of the system (four bars in a system, two systems on a page)"""
    en = lambda n: f'page {(n - 1) // 8 + 1} system {(n - 1) % 8 // 4 + 1} bar {(n - 1) % 4 + 1}'; zh = lambda n: f'第 {(n - 1) // 8 + 1} 頁第 {(n - 1) % 8 // 4 + 1} 系統第 {(n - 1) % 4 + 1} 小節'
    line = re.sub(r'第 (\d+)-(\d+) 小節', lambda m: f'{zh(int(m[1]))}到{zh(int(m[2]))}', re.sub(r'(?<!系統)第 (\d+) 小節', lambda m: zh(int(m[1])), line))
    return re.sub(r'(?:\bbars?|\brepeat|(?<=and)|(?<=,)) (\d+)(?:-(\d+))?(?!\d|st|nd|rd|th| system| bars? of)', lambda m: ('repeat ' if 'repeat' in m[0] else ' ' if m[0][0] == ' ' else '') + en(int(m[1])) + (f' - {en(int(m[2]))}' if m[2] else ''), line)


PLACED = {x: by_place(line) for x, (_, line) in {**SHOWN, **CHINESE}.items() if re.search(r'\bbars? \d|repeat \d|第 \d+(?:-\d+)? 小節', line) and not re.search(r'staff|行|system|系統', line)}


@pytest.mark.parametrize('shown', PLACED)
def test_a_bar_named_by_its_place_is_the_bar_with_that_number(drawn, capsys, shown):
    first, line = {**SHOWN, **CHINESE}[shown]; assert not re.search(r'\bbars? \d+-|repeat \d', PLACED[shown]) and PLACED[shown] != line; got = []
    for x in (line, PLACED[shown]):         # and the model is not asked (Drawn)
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
        if first:
            drawn.step(answer.main, first)
        capsys.readouterr(); drawn.step(answer.main, x); assert 'NOT ' not in capsys.readouterr().out, x
        d = json.loads((drawn.root / 'answers.json').read_text()); d.pop('said'); got.append(d)
    assert got[0] == got[1], PLACED[shown]


REFUSED = {'page 2 system 1 bar 2-4 are 3 beats long': 'please give the last bar by its page and system too', 'page 2 system 9 bar 1 is 3 beats long': 'page 2 has 2 systems as read here, not 9',
           '第 2 頁第 1 系統第 7 小節是 3 拍': 'system 1 of page 2 has 4 bars as read here, not 7', 'page 1 system 1 bar 2 note 1 S set G4; page 5 system 1 bar 1 swap S': 'page 5 has 0 systems'}


@pytest.mark.parametrize('line', REFUSED)
def test_a_place_there_is_not_is_told(drawn, capsys, line):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); capsys.readouterr(); drawn.step(answer.main, line); told = capsys.readouterr().out
    assert 'NOT APPLIED' in told and REFUSED[line] in told and ('becomes G4' in told) == ('G4' in line), told


def test_only_what_names_a_bar_by_its_place_is_rewritten():
    ss = [dict(page=p, system=k, ncol=4) for p in (1, 2) for k in (0, 1)]; f = lambda x: playing_order.by_number(x, ss)
    for x in ('page 2 system 1 staff 1 bars 9-10 are S Solo', 'L2 p2 s1: T, B', 'bar 12 is 3 beats long;\nyes. 第 2 頁第 1 系統第 2 行是 T。', 'page 2 systems 1+2 are one system'):
        assert f(x) == (x, [])
    assert f('p2 s1 b2, p2 s2 b1 and page 1, system 1, bar 1 are 3 beats long')[0] == 'bars 10, 13 and 1 are 3 beats long'
    assert f('第 2 頁第 1 系統第 2 小節，第 2 行') == ('第 10 小節，第 2 行', []) and f('第2頁第1個系統第2小節，第 2 頁第 2 系統是 T') == ('第 10 小節，第 2 頁第 2 系統是 T', [])
    assert f('第 2 頁第 1 系統第 2 小節、第 2 行') == ('第 10 小節、第 2 行', []) and f('第 2 頁第 1 系統第 2 小節、3 個系統')[1] == []
    assert f('第 2 頁第 2 系統第 4 小節後回到第 1 頁第 1 系統第 1 小節,第 20 小節後跳到第 2 頁第 1 系統第 1 小節') == ('第 16 小節後回到第 1 小節,第 20 小節後跳到第 9 小節', [])
    assert f('page 2 system 1 bar 2 swap S\npage 9 system 1 bar 1 swap S\ntempo half = 60')[0] == 'bar 10 swap S\n\ntempo half = 60'


def test_every_form_that_is_shown_has_a_case_here():
    whole = lambda x: re.search(r'\d', x) and re.search(r'\b(?:bars?|pages?|repeat|tempo|L\d)\b', x) and not x.startswith('--')
    text = open(os.path.join(HERE, '..', 'docs', 'usage.zh-TW.md'), encoding='utf-8').read(); quoted = {re.sub(r'^--answer "(.*)"$', r'\1', x) for x in re.findall(r'`([^`\n]+)`', text)}
    shown = {x for l in questions.GENERAL for x in re.findall(r'`([^`]+)`', l)} | {x for x in quoted if whole(x)}; assert len(shown) > 50
    assert shown - set(SHOWN) == set()
    assert set(re.findall(r'「([^」\n]*第 \d[^」\n]*)」', text)) - set(CHINESE) == set()


@pytest.mark.parametrize('line', ['S sings bars 7-9 only the 1st and last time', 'S sings bars 7-9 only the last time and the first time', 'S sings bars 7-9 only the 1st, 2nd, and the last time',
                                  'S 第 7-9 小節只在第 1 次和最後一次唱'])
def test_the_last_time_together_with_others_is_refused_and_told(drawn, capsys, line):
    """it was taken as the last time alone"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); capsys.readouterr(); drawn.step(answer.main, line); told = capsys.readouterr().out
    assert 'NOT APPLIED' in told and 'only by itself' in told and 'the 1st and 3rd time' in told and not json.loads((drawn.root / 'answers.json').read_text()).get('order'), told


@pytest.mark.parametrize('line, times', [('S 第 7-9 小節只在第 1 次、第 2 次唱', [1, 2]), ('S 第 7-9 小節只在第 1、2 次唱', [1, 2]), ('S 第 7-9 小節只在最後一次唱', 'last'), ('S sings bars 7-9 only the 1st time and the 2nd time', [1, 2]),
                                         ('S sings bars 7-9 only the last time', 'last')])
def test_the_times_that_are_taken(drawn, line, times):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, line); assert json.loads((drawn.root / 'answers.json').read_text())['order']['only'][0]['times'] == times
