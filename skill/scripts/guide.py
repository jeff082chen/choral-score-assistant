"""Render a "text, translation & expression" guide as PDF pages (stand-alone or appended to the score).

usage: python3 guide.py job.json translation.json OUT.pdf [--append-to annotated.pdf] [--page-size score|A4] [--measures a-b]
translation.json (see references/translation.md):
{
  "language": "zh-TW",
  "title": "Birthday Madrigals - 歌詞翻譯與表情提示",
  "general_notes": ["..."],
  "sections": [
    {"title": "1. It was a lover and his lass",
     "source": "Shakespeare, As You Like It (1599), V.iii",
     "lines": [["It was a lover and his lass,", "那是一個情郎和他的姑娘，"], ...],   # original / translation
     "glossary": [["ring time", "婚禮的季節（戒指的時節）"], ...],
     "notes": [{"where": "m. 1-16 (p. 1-2)", "text": "..."}]}
  ],
  "phrases": [...]          # in-score glosses, used by overlay.py, ignored here
}
Fonts: an embeddable TrueType font covering the translation is searched automatically
(style.translation_font in job.json overrides it).
"""
import argparse, json, os, sys
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
from pypdf import PdfReader, PdfWriter
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, register_text_font, find_font
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

LANG_FC = {'zh-tw': 'zh-tw', 'zh-hant': 'zh-tw', 'zh': 'zh-tw', 'zh-cn': 'zh-cn', 'zh-hans': 'zh-cn', 'ja': 'ja', 'ko': 'ko'}


def esc(t):
    return (t or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def guide_text_missing(tr, pdf_text):
    """-> (texts the guide was given, those not found in pdf_text). Compared without spaces and punctuation; a
    table cell that wrapped is read interleaved with its neighbours, so a cell also counts as found when each of
    its words is found"""
    from pdfreview import _norm
    have = _norm(pdf_text)
    want = [tr.get('title', '')] + list(tr.get('general_notes', []))
    for sec in tr.get('sections', []):
        want += [sec.get('title', ''), sec.get('source', '')] + [c for ln in sec.get('lines', []) for c in ln]
        want += [x for g in sec.get('glossary', []) for x in g] + [(n if isinstance(n, str) else n.get('text', '')) for n in sec.get('notes', [])]
    want = [t for t in want if t and _norm(t)]

    def interleaved(t):
        # the cell's characters in order within a short stretch of the page text (a wrapped cell is read line by
        # line together with the cells beside it; CJK has no spaces to split words on)
        t = _norm(t)
        start = have.find(t[0])
        while start >= 0:
            k, i = 0, start
            while i < len(have) and i - start <= 4 * len(t) + 40 and k < len(t):
                k += have[i] == t[k]
                i += 1
            if k == len(t):
                return True
            start = have.find(t[0], start + 1)
        return False
    missing = [t for t in want if _norm(t) not in have and not interleaved(t)]
    return want, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('translation'); ap.add_argument('out')
    ap.add_argument('--append-to', default='')
    ap.add_argument('--page-size', default='score', choices=['score', 'A4'])
    ap.add_argument('--lyrics', default='lyrics_final.json')
    ap.add_argument('--parts', default='')
    ap.add_argument('--measures', default='', help='measure index range a-b (as overlay.py): the lyric lines '
                    'the guide must cover; without it every page of the inventory with lyrics is expected')
    ap.add_argument('--release', default='final', choices=['final', 'checked'])
    ap.add_argument('--draft', action='store_true', help='write NAME.DRAFT.pdf when the release gate fails')
    a = ap.parse_args()
    job = load_job(a.job)
    tp = a.translation if os.path.isabs(a.translation) else wpath(job, a.translation)
    tr = json.load(open(tp))
    # the translation font must cover the translation-side text only: the IPA column is set in the Latin/IPA font
    # (v2.2: IPA + CJK in one coverage set matched no installed font)
    tr_cov = dict(tr)
    tr_cov['sections'] = [dict(sec, lines=[ln[-1:] for ln in sec.get('lines', [])]) for sec in tr.get('sections', [])]
    tr_cov.pop('phrases', None)
    every = json.dumps(tr_cov, ensure_ascii=False)
    lang = LANG_FC.get(tr.get('language', '').lower())
    fname, fpath = register_text_font('GTR', ''.join(ch for ch in every if ord(ch) > 0x2000 or ch.isalpha()),
                                      job['style'].get('translation_font'), lang)
    if not fname:
        sys.exit('No embeddable TrueType font covers this text. Install one (e.g. fonts-wqy-zenhei, Arial Unicode, '
                 'Microsoft JhengHei) or set style.translation_font in job.json - or write the guide as a document instead.')
    lat = find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'])
    pdfmetrics.registerFont(TTFont('GOR', lat))
    pdfmetrics.registerFont(TTFont('GORB', find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf',
                                                      '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'])))
    if a.page_size == 'score':
        mb = PdfReader(job['pdf']).pages[0].mediabox
        size = (float(mb.width), float(mb.height))
    else:
        size = A4
    H1 = ParagraphStyle('h1', fontName=fname, fontSize=15, leading=20, spaceAfter=8)
    H2 = ParagraphStyle('h2', fontName=fname, fontSize=12, leading=16, spaceBefore=10, spaceAfter=2,
                        textColor=colors.HexColor('#1f3a68'))
    SRC = ParagraphStyle('src', fontName=fname, fontSize=8.5, leading=11, textColor=colors.HexColor('#666666'), spaceAfter=4)
    ORI = ParagraphStyle('ori', fontName='GOR', fontSize=9.5, leading=13)
    TRN = ParagraphStyle('trn', fontName=fname, fontSize=9.5, leading=13)
    NOTE = ParagraphStyle('note', fontName=fname, fontSize=9, leading=13, leftIndent=8, spaceAfter=2)
    def lead(t):
        # Latin lead-ins in the bold Latin font; anything else in the translation font (DejaVu has no CJK:
        # v2.1 printed 'm. 6-23 女高音' as empty boxes)
        if all(ord(ch) < 0x2E80 for ch in t):
            return f'<font name="GORB">{esc(t)}</font>'
        return f'<font name="{fname}" color="#1f3a68">{esc(t)}</font>'
    import re as _re

    def mx(t):
        # rc4 (厝 real run): the CJK font has no combining marks - Tâi-lô 'hn̄g' (n + U+0304) in a note printed as
        # a missing glyph. Latin runs that carry a combining mark are set in the Latin font (DejaVu has them)
        out = []
        for run in _re.findall(r'[A-Za-z\u00C0-\u024F\u0300-\u036F\u1E00-\u1EFF\u207F-]+|[^A-Za-z\u00C0-\u024F\u0300-\u036F\u1E00-\u1EFF\u207F-]+', t):
            if any(0x300 <= ord(ch) <= 0x36F for ch in run):
                out.append(f'<font name="GOR">{esc(run)}</font>')
            else:
                out.append(esc(run))
        return ''.join(out)
    story = [Paragraph(esc(tr.get('title', 'Text & translation')), H1)]
    for g in tr.get('general_notes', []):
        story.append(Paragraph(mx(g), NOTE))
    W = size[0] - 36 * mm
    for sec in tr.get('sections', []):
        block = [Paragraph(esc(sec.get('title', '')), H2)]
        if sec.get('source'):
            block.append(Paragraph(esc(sec['source']), SRC))
        lines = sec.get('lines', [])
        three = any(len(ln) == 3 for ln in lines)
        IPA = ParagraphStyle('ipa', parent=ORI, textColor=colors.HexColor('#7a1f66'))
        # v2.2: [original, IPA, translation] when the lines carry the sung IPA (the reference for every syllable
        # whose IPA had no room in the score and went to a page footnote)
        lat = lambda t: all(ord(ch) < 0x2E80 for ch in t)   # 3.0: ’ (U+2019) is Latin punctuation, CJK starts at U+2E80
        SUB = ParagraphStyle('sub', parent=TRN, textColor=colors.HexColor('#1f3a68'))
        # a sub-heading row in the source column may be in the translation language (CJK has no glyphs in DejaVu)
        c0 = lambda t: Paragraph(esc(t), ORI if lat(t) else SUB)
        rows = [([c0(ln[0]), Paragraph(esc(ln[1]), IPA), Paragraph(mx(ln[2]), TRN)] if three else
                 [c0(ln[0]), Paragraph(mx(ln[-1]), TRN)]) for ln in lines]
        if rows:
            tb = Table(rows, colWidths=[W * 0.34, W * 0.33, W * 0.33] if three else [W * 0.5, W * 0.5])
            tb.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
                                    ('TOPPADDING', (0, 0), (-1, -1), 1.5)]))
            block.append(tb)
        story.append(KeepTogether(block[:3]))
        story += block[3:]
        if sec.get('glossary'):
            story.append(Spacer(1, 4))
            for w, m in sec['glossary']:
                story.append(Paragraph(f'{lead(w)}  {mx(m)}', NOTE))
        for n in sec.get('notes', []):
            if isinstance(n, str):          # rc4 (厝 real run): a plain-string note is accepted as {"text": ...}
                n = {'text': n}
            where = f'{lead(n.get("where", ""))}  ' if n.get('where') else ''
            story.append(Paragraph(where + mx(n.get('text', '')), NOTE))
    # ---- release (3.0, P0-06 / P0-08): the translation must cover the current, reviewed lyrics of the planned
    # parts; a guide appended to an annotated copy is derived from that copy's release and never better than it
    import release as REL, textqa, inventory as INV
    from score import load as load_score
    root = os.path.dirname(job['_path'])
    sc = load_score(wpath(job, 'score.json'))
    from midi import resolve_parts
    sel = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()]) if a.parts else [p['id'] for p in sc['parts']]
    lp = a.lyrics if os.path.isabs(a.lyrics) else wpath(job, a.lyrics)
    lyr = json.load(open(lp)) if os.path.exists(lp) else {}
    inv = INV.load(job) if os.path.exists(INV.path_of(job)) else None
    three = any(len(ln) == 3 for sec in tr.get('sections', []) for ln in sec.get('lines', []))
    mr = tuple(int(x) for x in a.measures.split('-')) if a.measures else None
    bl = textqa.text_blockers(sc, sel, mr, lyr, tr, dict(ipa=three, translation=True), inv, root)
    try:
        R = REL.Release(root, job, 'guide', [os.path.abspath(a.out)], parts=sel, mrange=mr, level=a.release, allow_draft=a.draft,
                        derived_from=os.path.abspath(a.append_to) if a.append_to else None,
                        extra=dict(translation=tp, lyrics=lp) if a.append_to else
                        dict(translation=qa_sha(tp), lyrics=qa_sha(lp), page_size=a.page_size), kind='guide')
    except REL.ReleaseError as e:
        sys.exit(str(e))
    with R:
        gate = R.preflight(None, extra_blockers=bl)
        for b in gate['blockers'][:12]:
            print(f'  blocker {b["code"]}: {b["message"]}')
        if not gate['ok'] and not a.draft:
            R.commit(dict(kind='guide'))
            sys.exit('BLOCKED: the guide is not formal (fix the blockers, or --draft)')
        cand = R.candidate(a.out)
        tmp = cand if not a.append_to else cand + '.guide.pdf'
        SimpleDocTemplate(tmp, pagesize=size, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                          bottomMargin=16 * mm, title=tr.get('title', '')).build(story)
        n_app = 0
        if a.append_to:
            w = PdfWriter()
            for p in PdfReader(a.append_to).pages:
                w.add_page(p)
                n_app += 1
            for p in PdfReader(tmp).pages:
                w.add_page(p)
            with open(cand, 'wb') as f:
                w.write(f)
            os.remove(tmp)
        n_guide = len(PdfReader(cand).pages) - n_app
        # 3.0 rc3 readback: every text the guide was given must be in the written PDF's text layer (a missing
        # glyph, a dropped row or a broken font shows here); compared without spaces and punctuation
        import pdfplumber
        with pdfplumber.open(cand) as pp:
            want, missing = guide_text_missing(tr, '\n'.join((pg.extract_text() or '') for pg in pp.pages[n_app:]))
        if missing:
            print(f'  readback: {len(missing)} texts not found in the PDF, e.g. {missing[:3]}')
        R.verified(a.out, n_guide > 0 and not missing, dict(pages=n_guide + n_app, appended_to=n_app,
                                                           texts=len(want), texts_missing=missing[:20]))
        res = R.commit(dict(kind='guide', translation=os.path.relpath(tp, root), font=fpath, parts=sel))
    pend = REL.visual_problems(root, job, res['record']) if res.get('record') else []
    for m in res['outputs']:
        print(f'  {res["status"]}{" committed, PENDING_VISUAL_REVIEW" if pend else ""}: {m["path"]}  (font: {fpath})')
    if pend:
        print('  next (rc4): pdfreview.py tiles job.json OUT.pdf, look at every page, pdfreview.py visual ... '
              '--pages 1-N --reviewer NAME; release.py status shows CURRENT only then')
    if res['status'] not in ('FINAL', 'CHECKED'):
        sys.exit(3)


def qa_sha(p):
    import qa
    return qa.file_sha(p) if p and os.path.exists(p) else None


if __name__ == '__main__':
    main()
