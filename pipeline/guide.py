#!/usr/bin/env python3
"""Lyric guide: the sung text, its romanisation where the script is not Latin, a translation and notes for the
singers, written by the local model from the OCR draft of the lyric lines. Appended to the note-name PDFs.

usage: guide.py JOB.json [--model qwen3.8:27b-q4_K_M] [--host http://localhost:11434] [--target 繁體中文（台灣用語）]
needs: work/lyrics.json and work/lyric_notes.json (pipeline/lyrics.py)
writes: work/guide.json        what the model answered and the OCR text it was given
        out/lyrics_guide.md    the guide as text
        work/guide/g-NN.png    the same as pages (annotate.py appends them to its PDFs)
The guide is a draft and says so on every page: the model sees OCR text only, not the score. The OCR text of
every voice is printed after the guide, with page numbers, so that each line can be checked against the print.
Without a model (no server) the guide holds the OCR text only.
"""
import argparse, collections, json, os, re, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'skill', 'scripts'))

SCHEMA = dict(type='object', required=['language', 'lines', 'analysis'], properties=dict(
    language=dict(type='string'), work=dict(type='string'),
    lines=dict(type='array', items=dict(type='object', required=['text', 'romanisation', 'translation', 'unsure'], properties=dict(
        text=dict(type='string'), romanisation=dict(type='string'), translation=dict(type='string'), unsure=dict(type='boolean')))),
    analysis=dict(type='string'), singing=dict(type='string')))

PROMPT = '''The text below was read by OCR from the lyric lines of a choral score, voice by voice, in score order.
OCR makes mistakes: wrong letters, stray symbols, lost or split words; word parts joined by "-" belong together;
voices often sing the same words at different times, and some sing only vocables (doo, ah, la).

Answer in JSON:
- "language": the language of the lyrics.
- "work": title and author of the text if you recognise it with confidence, else "".
- "lines": the sung text restored line by line, each line once, in the order it is first sung. Use only what the
  OCR text supports; where you had to guess a word set "unsure" to true. For each line give "romanisation"
  (how it is pronounced, in the usual romanisation of that language: pinyin for Mandarin, Tâi-lô for Taiwanese,
  Hepburn for Japanese ...; "" when the lyrics are already in Latin letters) and "translation" into {target}.
- "analysis": in {target}, 150 to 300 characters: what the text says, its images and mood.
- "singing": in {target}, up to 150 characters: what follows for the singers (diction, stress, colour).

OCR text:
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


def ask(host, model, prompt, timeout):
    body = dict(model=model, stream=False, think=False, format=SCHEMA, options=dict(temperature=0, num_ctx=16384, num_predict=6000),
                messages=[dict(role='user', content=prompt)])
    req = urllib.request.Request(host.rstrip('/') + '/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.loads(json.load(urllib.request.urlopen(req, timeout=timeout))['message']['content'])


def markdown(g, texts, model):
    L = ['# 歌詞導讀（草稿）', '',
         f'> 本頁由本地模型 {model} 依歌詞 OCR 草稿產生，模型沒有看譜面，內容未經人工核對。' if g else
         '> 沒有可用的本地模型，以下只有歌詞 OCR 草稿。',
         '> 每一行請對照文末「OCR 原始歌詞」與譜面確認；標「？」的行是模型自己猜字的地方。', '']
    if g:
        L += [f'- 語言：{g["language"]}'] + ([f'- 出處：{g["work"]}'] if g.get('work') else []) + ['', '## 歌詞、拼音與翻譯', '']
        for i, ln in enumerate(g['lines'], 1):
            L.append(f'{i}. {"？ " if ln.get("unsure") else ""}{ln["text"]}')
            if ln.get('romanisation'):
                L.append(f'   {ln["romanisation"]}')
            L += [f'   {ln["translation"]}', '']
        L += ['## 解析', '', g['analysis'], '']
        if g.get('singing'):
            L += ['## 演唱提示', '', g['singing'], '']
    L += ['## OCR 原始歌詞（核對依據）', '']
    for v, lines in texts.items():
        L.append(f'### {v}')
        L += [f'- 第 {p} 頁：{t}' for p, t in lines] + ['']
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


def pages(md, out_dir, width=1654, height=2339):
    """the guide as page images (A4 at 200 dpi), plain layout: headings larger, lines wrapped by their drawn width"""
    from PIL import Image, ImageDraw, ImageFont
    fp = cjk_font()
    if not fp:
        return []
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        os.remove(os.path.join(out_dir, f))
    fonts = {k: ImageFont.truetype(fp, s) for k, s in (('h1', 52), ('h2', 40), ('p', 30))}
    margin, imgs, img, dr, y = 130, [], None, None, 0

    def new():
        nonlocal img, dr, y
        img = Image.new('RGB', (width, height), 'white'); dr = ImageDraw.Draw(img); y = margin; imgs.append(img)
    new()
    for raw in md.split('\n'):
        kind = 'h1' if raw.startswith('# ') else 'h2' if raw.startswith('#') else 'p'
        text = raw.lstrip('#> ').rstrip() if kind != 'p' or raw.startswith('>') else raw.rstrip()
        indent = (len(text) - len(text.lstrip())) * 14
        text = text.strip(); font = fonts[kind]; lh = int(font.size * 1.5)
        if not text:
            y += lh // 2; continue
        rows, cur = [], ''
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
        y += lh // 3 if kind != 'p' else 0
    paths = []
    for i, im in enumerate(imgs):
        paths.append(os.path.join(out_dir, f'g-{i + 1:02d}.png')); im.save(paths[-1])
    return paths


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--target', default='繁體中文（台灣用語）'); ap.add_argument('--timeout', type=int, default=1800)
    ap.add_argument('--no-model', action='store_true'); ap.add_argument('--out')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    texts = voice_text(work)
    g = err = None
    if texts and not a.no_model:
        text = '\n'.join(f'[{v}]\n' + '\n'.join(t for _, t in lines) for v, lines in texts.items())
        try:
            g = ask(a.host, a.model, PROMPT.replace('{target}', a.target).replace('{text}', text), a.timeout)
        except Exception as e:
            err = f'{type(e).__name__}: {e}'
    json.dump(dict(model=a.model if g else None, error=err, answer=g, ocr={v: l for v, l in texts.items()}),
              open(os.path.join(work, 'guide.json'), 'w'), ensure_ascii=False, indent=1)
    md = markdown(g, texts, a.model)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out')
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, 'lyrics_guide.md'), 'w').write(md)
    pg = pages(md, os.path.join(work, 'guide'))
    print(json.dumps(dict(voices=len(texts), lines=len(g['lines']) if g else 0, unsure=sum(l.get('unsure', False) for l in g['lines']) if g else 0,
                          model=bool(g), error=err, pages=len(pg)), ensure_ascii=False))


if __name__ == '__main__':
    main()
