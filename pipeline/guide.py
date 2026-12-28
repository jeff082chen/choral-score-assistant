#!/usr/bin/env python3
"""Lyric guide: the sung text, its romanisation where the script is not Latin, a translation and notes for the
singers, written by the local model from the words it reads in the score. Appended to the note-name PDFs.

usage: guide.py JOB.json [--model qwen3.8:27b-q4_K_M] [--host http://localhost:11434] [--target 繁體中文（台灣用語）]
needs: work/fused.json, work/voices.json; work/lyrics.json and work/lyric_notes.json (pipeline/lyrics.py) when no model reads
writes: work/guide_read.json   the words the model read from the image of every system (kept: a second run reads
                               only what is missing)
        work/guide.json        what the model answered and the text it was given
        out/lyrics_guide.md    the guide as text
        work/guide/g-NN.png    the same as pages (annotate.py appends them to its PDFs)
The words are read by the model from the picture of each system (tesseract cannot read Chinese lyric lines between
staves well enough); the guide is then written from that reading. It is a draft and says so on every page. The
words as read are printed after the guide, voice by voice with page numbers, so that each line can be checked
against the print. Without a model (no server) the guide holds the tesseract draft of the words only.
"""
import argparse, base64, collections, json, os, sys, unicodedata, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lexicon
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402

SCHEMA = dict(type='object', required=['language', 'lines', 'analysis'], properties=dict(
    language=dict(type='string'), work=dict(type='string'),
    lines=dict(type='array', items=dict(type='object', required=['text', 'romanisation', 'translation', 'unsure'], properties=dict(
        text=dict(type='string'), romanisation=dict(type='string'), translation=dict(type='string'), unsure=dict(type='boolean')))),
    analysis=dict(type='string'), singing=dict(type='string')))

READ_SCHEMA = dict(type='object', required=['staves'], properties=dict(staves=dict(type='array', items=dict(
    type='object', required=['voice', 'lyrics', 'romanisation'], properties=dict(
        voice=dict(type='string'), lyrics=dict(type='string'), romanisation=dict(type='string'))))))

READ_PROMPT = '''This is one system of a choral score. Its voice staves from top to bottom are: {voices}.
For each of these staves, copy the words printed under it exactly, in their own script, left to right; join the
syllables of a word that are split by hyphens. If a romanisation is printed together with the words, copy it to
"romanisation", else "". A staff without words gets "". Do not translate and do not complete from memory:
write □ for a character you cannot read. Tempo and expression marks (Adagio, rit., mf, dolce) are not words.'''

PROMPT = '''The text below was read from the lyric lines of a choral score, voice by voice, in score order.
The reading makes mistakes: wrong letters or characters, lost or split words; word parts joined by "-" belong together;
voices often sing the same words at different times, and some sing only vocables (doo, ah, la).

{known}
Answer in JSON:
- "language": the language of the lyrics.
- "work": title and author of the text if you recognise it with confidence, else "".
- "lines": the whole sung text as the lines of the poem, in the order of the poem (verse 1 before verse 2).
  The text below is cut where a system of the score ends, not where a line of the poem ends, and voices repeat
  words: join the pieces, cut them into the poem's lines, and list every line once only, leaving none out; vocables
  and sighs (Ah, Doo, Woo) get one line at most. Use only what the text below supports; where you had to guess a word set "unsure" to true. For each line give "romanisation"
  (how it is pronounced, in the usual romanisation of that language: pinyin for Mandarin, Tâi-lô for Taiwanese,
  Hepburn for Japanese ...; "" when the lyrics are already in Latin letters) and "translation" into {target}.
- "analysis": in {target}, 150 to 300 characters: what the text says, its images and mood. Do not name a poet,
  composer or source there.
- "singing": in {target}, up to 150 characters: what follows for the singers (diction, stress, colour).

Text read from the score:
{text}'''


def voice_text(work):
    """-> {voice: [(page, line of words)]} in score order, words joined over their hyphens"""
    lyr = json.load(open(os.path.join(work, 'lyrics.json')))
    part = {r['sid']: r['part'] for r in json.load(open(os.path.join(work, 'lyric_notes.json')))}
    out = collections.defaultdict(list)
    for sid, rec in lyr.items():
        if sid.startswith('_') or not rec.get('syllables'):
            continue
        words, w = [], ''
        for t in rec['syllables']:
            w += t['text'].strip('-_ ')
            if not t.get('hy'):
                words.append(w); w = ''
        line = ' '.join(x for x in words + [w + '-' if w else ''] if x)
        if line:
            out[part.get(sid, '?')].append((rec['page'], line))
    return out


def read_systems(work, host, model, timeout):
    """the words under every voice staff, read by the model from the picture of each system
    -> {voice: [(page, words, printed romanisation)]}"""
    import cv2
    fused = BAR.fusion(work); vj = json.load(open(os.path.join(work, 'voices.json')))
    path = os.path.join(work, 'guide_read.json')
    done = json.load(open(path)) if os.path.exists(path) else {}
    out = collections.defaultdict(list); imgs = {}; failed = []
    lpath = os.path.join(work, 'lyrics.json'); draft = {}
    if os.path.exists(lpath):
        draft = {sid: ' '.join(t['text'] + ('-' if t.get('hy') else '') for t in rec.get('syllables', []))
                 for sid, rec in json.load(open(lpath)).items() if not sid.startswith('_')}
    for si, s in enumerate(fused['systems']):
        vs = [(k, '+'.join(r['voices'])) for k, r in enumerate(vj['systems'][si]['staves']) if r['role'] == 'voice' and r['voices']]
        if not vs:
            continue
        key = f'p{s["page"]}.s{s["system"]}'
        if key not in done:
            p = s['page']
            if p not in imgs:
                imgs = {p: cv2.imread(os.path.join(work, 'pages', f'p-{p:03d}.png'))}
            first, last = s['staves'][vs[0][0]], s['staves'][vs[-1][0]]
            sp = first['spacing']; img = imgs[p]
            # the voice staves with the room for words under the last one (down to the next staff when there is one)
            below = [st['top'] for st in s['staves'] if st['top'] > last['bottom']]
            y0 = max(0, int(first['top'] - 4 * sp)); y1 = int(min(below[0] - sp if below else last['bottom'] + 8 * sp, img.shape[0]))
            crop = img[y0:y1]
            k = min(1.0, 1800 / crop.shape[1])
            crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else crop
            b64 = base64.b64encode(cv2.imencode('.png', crop)[1].tobytes()).decode()
            try:        # a system the model cannot finish (it runs on in repeated syllables) is left out and named
                ans = ask(host, model, READ_PROMPT.replace('{voices}', ', '.join(v for _, v in vs)), 300, READ_SCHEMA, [b64], 1200)
            except (ValueError, OSError) as e:      # then the tesseract draft of these staves stands in, where there is one
                failed.append(f'{key}: {type(e).__name__}')
                ans = dict(staves=[dict(lyrics=draft.get(f'{key}.st{k}', ''), romanisation='') for k, _ in vs])
            done[key] = [dict(voice=v, lyrics=(r.get('lyrics') or '').strip(), romanisation=(r.get('romanisation') or '').strip())
                         for (_, v), r in zip(vs, ans['staves'])]
            dump_atomic({k: v for k, v in done.items() if not any(f.startswith(k + ':') for f in failed)}, path,
                        ensure_ascii=False, indent=1)       # a failed system is tried again by the next run
        for r in done[key]:
            if r['lyrics']:
                out[r['voice']].append((s['page'], r['lyrics'], r['romanisation']))
    return out, failed


def ask(host, model, prompt, timeout, schema=SCHEMA, images=None, num_predict=6000):
    body = dict(model=model, stream=False, think=False, format=schema, options=dict(temperature=0, num_ctx=16384, num_predict=num_predict),
                messages=[dict(role='user', content=prompt, **(dict(images=images) if images else {}))])
    req = urllib.request.Request(host.rstrip('/') + '/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.loads(json.load(urllib.request.urlopen(req, timeout=timeout))['message']['content'])


def markdown(g, texts, model):
    L = ['# 歌詞導讀（草稿）', '',
         f'> 本頁由本地模型 {model} 從譜面圖片讀出歌詞後產生，內容未經人工核對。' if g else
         '> 沒有可用的本地模型，以下只有歌詞的 OCR 草稿。',
         '> 每一行請對照文末「讀到的歌詞」與譜面確認；標「？」的行是模型自己猜字的地方。', '']
    if g:
        L += [f'- 語言：{g["language"]}' + (f'（{g["language_why"]}）' if g.get('language_why') else '')] \
            + ([f'- 拼音：{g["romanisation_from"]}'] if g.get('romanisation_from') else []) + ([f'- 出處：{g["work"]}'] if g.get('work') else []) + ['', '## 歌詞、拼音與翻譯', '']
        for i, ln in enumerate(g['lines'], 1):
            L.append(f'{i}. {"？ " if ln.get("unsure") else ""}{ln["text"]}')
            if ln.get('romanisation'):
                L.append(f'   {ln["romanisation"]}')
            L += [f'   {ln["translation"]}', '']
        L += ['## 解析', '', g['analysis'], '']
        if g.get('singing'):
            L += ['## 演唱提示', '', g['singing'], '']
    L += ['## 讀到的歌詞（核對依據）', '']
    for v, lines in texts.items():
        L.append(f'### {v}')
        L += [f'- 第 {ln[0]} 頁：{ln[1]}' + (f'　〔{ln[2]}〕' if len(ln) > 2 and ln[2] else '') for ln in lines] + ['']
    return '\n'.join(L) + '\n'


def cjk_font():
    import subprocess
    for p in ('/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/STHeiti Light.ttc',
              '/System/Library/Fonts/Hiragino Sans GB.ttc', '/Library/Fonts/Arial Unicode.ttf'):
        if os.path.exists(p):
            return p
    try:
        p = subprocess.run(['fc-match', '-f', '%{file}', ':lang=zh-tw'], capture_output=True, text=True).stdout
        return p if p and os.path.exists(p) else None
    except Exception:
        return None


def one_line(text):
    """without the characters that end a paragraph (Unicode bidirectional class B): the text layout takes one paragraph and gives an error at them. The text
    layer of some PDF pages has them among its letters"""
    return ''.join(ch for ch in text if unicodedata.bidirectional(ch) != 'B')


def pages(md, out_dir, width=1654, height=2339):
    """the guide as page images (A4 at 200 dpi), plain layout: headings larger, lines wrapped by their drawn width. A line or a page that cannot be drawn
    does not stop the others -> (paths, [what is missing, for the report])"""
    from PIL import Image, ImageDraw, ImageFont
    fp = cjk_font()
    if not fp:
        return [], ['no page was drawn: no font with Chinese characters was found']
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        os.remove(os.path.join(out_dir, f))
    fonts = {k: ImageFont.truetype(fp, s) for k, s in (('h1', 52), ('h2', 40), ('p', 30))}
    margin, imgs, img, dr, y, lost, missing = 130, [], None, None, 0, {}, []

    def new():
        nonlocal img, dr, y
        img = Image.new('RGB', (width, height), 'white'); dr = ImageDraw.Draw(img); y = margin; imgs.append(img)
    new()
    for raw in md.split('\n'):
        kind = 'h1' if raw.startswith('# ') else 'h2' if raw.startswith('#') else 'p'
        text = raw.lstrip('#> ').rstrip() if kind != 'p' or raw.startswith('>') else raw.rstrip()
        indent = (len(text) - len(text.lstrip())) * 14
        text = one_line(text).strip(); font = fonts[kind]; lh = int(font.size * 1.5)
        if not text:
            y += lh // 2; continue
        rows, cur = [], ''
        try:
            for ch in text:
                if dr.textlength(cur + ch, font=font) > width - 2 * margin - indent:
                    cut = cur.rfind(' ') if ch != ' ' and ' ' in cur[len(cur) // 2:] else len(cur)
                    rows.append(cur[:cut]); cur = cur[cut:].lstrip() + ch
                else:
                    cur += ch
            for r in rows + [cur]:
                if y + lh > height - margin:
                    new()
                dr.text((margin + indent, y), r, fill=(90, 90, 90) if raw.startswith('>') else (0, 0, 0), font=font)
                y += lh
        except Exception as e:
            lost.setdefault((len(imgs), f'{type(e).__name__}: {e}'), []).append(text)
        y += lh // 3 if kind != 'p' else 0
    paths = []
    for i, im in enumerate(imgs):
        to = os.path.join(out_dir, f'g-{i + 1:02d}.png')
        try:
            im.save(to); paths.append(to)
        except Exception as e:
            missing.append(f'page {i + 1} of the guide was not drawn ({type(e).__name__}: {e})')
            if os.path.exists(to):          # begun and not finished: annotate.py would open it
                os.remove(to)
    return paths, missing + [f'page {n} of the guide lacks {len(x)} line{"s" * (len(x) > 1)} that could not be drawn ({why})' for (n, why), x in lost.items()]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--target', default='繁體中文（台灣用語）'); ap.add_argument('--timeout', type=int, default=1800)
    ap.add_argument('--no-model', action='store_true'); ap.add_argument('--out')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    g = err = None; texts = {}; unread = []
    if not a.no_model:
        try:
            texts, unread = read_systems(work, a.host, a.model, a.timeout)
        except Exception as e:
            err = f'reading the words: {type(e).__name__}: {e}'
    if err or a.no_model:
        texts = voice_text(work) if os.path.exists(os.path.join(work, 'lyrics.json')) else {}
    elif texts:
        text = '\n'.join(f'[{v}]\n' + '\n'.join(ln[1] + (f'  ({ln[2]})' if ln[2] else '') for ln in lines) for v, lines in texts.items())
        import questions
        ans_ = questions.load_answers(a.job); accent = questions.setting(ans_, 'hakka_accent')
        stated = questions.setting(ans_, 'lyrics_language')
        toks = [lexicon.tokens(ln[1]) for lines in texts.values() for ln in lines]
        prompt = PROMPT.replace('{target}', a.target).replace('{text}', text)
        try:
            g = ask(a.host, a.model, prompt.replace('{known}', f'The language of the lyrics is {stated}.\n' if stated else ''), a.timeout)
            # Taiwanese and Hakka are told apart by their words (lexicon.py); when that overrules the model, it writes again
            kind, why, data = lexicon.decide(g['language'], toks, stated, accent)
            if kind and not lexicon.KINDS[kind]['label'].search(g['language']):
                g = ask(a.host, a.model, prompt.replace('{known}', f'The language of the lyrics is {lexicon.KINDS[kind]["name"]}.\n'), a.timeout)
                g['language'] = lexicon.KINDS[kind]['name']
            printed = sum(bool(ln[2]) for lines in texts.values() for ln in lines)
            if data and 2 * printed < len(toks):       # the score prints no romanisation: the dictionary's, not the model's
                want = {ln['text']: lexicon.tokens(ln['text']) for ln in g['lines']}
                pron, unsure, keep = lexicon.kept(work, lexicon.scheme(kind, accent, ''), want)
                lexicon.read(want, kind, data, pron, unsure, lambda prompt, schema: ask(a.host, a.model, prompt, a.timeout, schema, None, 3000))
                keep()
                for ln in g['lines']:       # a reading the model chose among several, or gave itself, is followed by "?"
                    ln['romanisation'] = ' '.join(s_ + ('?' if k in unsure[ln['text']] else '') for k, s_ in enumerate(pron[ln['text']]))
                g['romanisation_from'] = ('教育部辭典' + (f'（{lexicon.ACCENT_NAMES[accent]}腔）' if kind == 'hakka' else '')
                                          + '逐詞查得；帶「?」的音節是多音字或辭典未單獨收錄的字，由本地模型從辭典列出的讀音中選出，請核對')
            if kind:
                g['language_why'] = why
        except Exception as e:
            err = f'{type(e).__name__}: {e}'
    said = dict(model=a.model if g else None, error=err, answer=g, read={v: l for v, l in texts.items()})
    dump_atomic(said, os.path.join(work, 'guide.json'), ensure_ascii=False, indent=1)
    md = markdown(g, texts, a.model)
    if unread:
        md += '\n## 模型沒有讀完的系統（這幾處用的是 OCR 草稿）\n\n' + '\n'.join(f'- {u}' for u in unread) + '\n'
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out')
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, 'lyrics_guide.md'), 'w').write(md)
    try:
        pg, missing = pages(md, os.path.join(work, 'guide'))
    except Exception as e:
        pg, missing = [], [f'no page was drawn ({type(e).__name__}: {e})']
    if missing:          # for the report
        dump_atomic(dict(said, not_drawn=missing), os.path.join(work, 'guide.json'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(voices=len(texts), lines=len(g['lines']) if g else 0, unsure=sum(l.get('unsure', False) for l in g['lines']) if g else 0,
                          model=bool(g), error=err, unread=unread, pages=len(pg)), ensure_ascii=False))


if __name__ == '__main__':
    main()
