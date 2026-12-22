"""The words of a page's text layer that can be used as text, by what the PDF itself records - never by whether a word
looks like one.

A character shown has no text where
  - its code leads to none: the font is composite (Type0) with the encoding Identity-H or Identity-V, its ToUnicode map
    has no entry for the code (or there is no map, or an empty one), and its character collection is not one of Adobe's
    (ISO 32000-1 9.10.2: with one of those the codes do lead to Unicode). pdftotext then writes the number of the glyph
    as if it were a character. Judged code by code: the codes the map does have stay text;
  - it came out as a private-use character, which has no meaning outside its font.
A word is left out, as if the layer did not have it, where it holds a control, unassigned or surrogate character, or a
character without text and no letter. Beside letters a character without text is a ligature (Th, fi): the word stays where
it is, with that character in it.

A page whose characters are all shown in text rendering mode 3 (invisible, ISO 32000-1 9.3.6) is an image somebody else's
OCR was laid over: one reading of the page, not what was typeset. It is left out where not one of its characters is of
a script the language of the lyrics is written in (SCRIPTS); a language not listed there is not checked.

A page whose text layer cannot be taken apart (Unreadable: pypdf cannot parse it, or a font or an operator lacks a part it
must have) is read as a page without one, and that is said (lyric_text.read, fuse.py). Any other error stops the step.

Known limit: a music font whose map gives letters (a notehead as the ligature oe) cannot be told by any of this."""
import collections, os, re, tempfile, unicodedata
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import ContentStream, DecodedStreamObject, DictionaryObject, NameObject, TextStringObject

COLLECTIONS = {'GB1', 'CNS1', 'Japan1', 'Korea1'}        # Adobe-GB1 and so on (ISO 32000-1 9.10.2)
INVISIBLE = 3                                             # text rendering mode (ISO 32000-1 table 106)
HAN, LATIN = {'CJK'}, {'LATIN'}
SCRIPTS = dict({'chi_tra': HAN, 'chi_sim': HAN, 'jpn': HAN | {'HIRAGANA', 'KATAKANA'}, 'kor': HAN | {'HANGUL'}},
               **{k: LATIN for k in ('eng', 'deu', 'fra', 'ita', 'spa', 'por', 'lat', 'nld', 'est', 'fin', 'vie')})


class Unreadable(Exception):
    """the text layer of a page cannot be taken apart; what it says is why"""


def said_unreadable(why):
    return f'the text layer of the page could not be taken apart ({why}): not used, the lyrics are read from the image'


def say_unreadable(systems, trouble):
    """trouble ({page: why}) said once a page, in the conflicts of its first system: the review list and the report show them"""
    for page, why in trouble.items():
        next(s for s in systems if s['page'] == page)['conflicts'].append(said_unreadable(why))


def need(ok, what):
    if not ok:
        raise Unreadable(what)


def obj(x):
    return x.get_object() if x is not None else None


def raw(x):
    return x if isinstance(x, bytes) else x.original_bytes


NEEDS = (b'Tr', b'Tf', b'Tj', b'TJ', b"'", b'"', b'Do')              # the operators read here, each with an operand


def shown(page, reader):
    """what a page shows as text -> ({id of the font: (font, [strings as bytes])}, {rendering mode: characters})"""
    fonts, modes = {}, collections.Counter()

    def walk(resources, stream, font, mode, inside):
        saved = []
        for args, op in ContentStream(stream, reader).operations:
            need(args or op not in NEEDS, f'the operator {op.decode("latin-1")} of its content has no operand')
            if op == b'q':
                saved.append((font, mode))
            elif op == b'Q' and saved:
                font, mode = saved.pop()
            elif op == b'Tr':
                need(isinstance(args[0], (int, float)), 'the operator Tr of its content has no number')
                mode = int(args[0])
            elif op == b'Tf':
                font = obj((obj(resources.get('/Font')) or {}).get(args[0]))
                need(font is None or isinstance(font, DictionaryObject), f'its font {args[0]} is not a dictionary')
            elif op in (b'Tj', b'TJ', b"'", b'"'):
                texts = [raw(x) for x in (args[0] if op == b'TJ' else args[-1:]) if isinstance(x, (TextStringObject, bytes))]
                modes[mode] += sum(map(len, texts))
                if font is not None:
                    fonts.setdefault(id(font), (font, []))[1].extend(texts)
            elif op == b'Do':
                form = obj((obj(resources.get('/XObject')) or {}).get(args[0]))
                if form is not None and form.get('/Subtype') == '/Form' and id(form) not in inside:
                    walk(obj(form.get('/Resources')) or resources, form, font, mode, inside | {id(form)})

    contents = page.get_contents()
    if contents is not None:
        walk(obj(page.get('/Resources')) or {}, contents, None, 0, frozenset())
    return fonts, +modes


def codes(strings):
    """the character codes in strings of a font with the encoding Identity: two bytes each"""
    return {int.from_bytes(s[i:i + 2], 'big') for s in strings for i in range(0, len(s) - 1, 2)}


def mapped(data):
    """the codes a ToUnicode map has an entry for"""
    text, out = data.decode('latin-1'), set()
    for part in re.findall(r'beginbfchar(.*?)endbfchar', text, re.S):
        out |= {int(a, 16) for a in re.findall(r'<\s*([0-9A-Fa-f]+)\s*>\s*<[^>]*>', part)}
    for part in re.findall(r'beginbfrange(.*?)endbfrange', text, re.S):
        for a, z in re.findall(r'<\s*([0-9A-Fa-f]+)\s*>\s*<\s*([0-9A-Fa-f]+)\s*>\s*(?:<[^>]*>|\[[^\]]*\])', part):
            out |= set(range(int(a, 16), int(z, 16) + 1))
    return out


def without_text(font, strings):
    """the codes shown in a font that lead to no character"""
    if font.get('/Subtype') != '/Type0' or obj(font.get('/Encoding')) not in ('/Identity-H', '/Identity-V'):
        return set()
    given = obj(font.get('/ToUnicode'))
    if given is not None and not hasattr(given, 'get_data'):                 # a map only named is one
        return set()
    below = obj(font.get('/DescendantFonts'))
    need(isinstance(below, list) and below and isinstance(obj(below[0]), DictionaryObject),
         f'its composite font {font.get("/BaseFont")} has no descendant font')
    info = obj(obj(below[0]).get('/CIDSystemInfo')) or {}
    order = obj(info.get('/Ordering'))
    if (order.decode('latin-1') if isinstance(order, bytes) else order) in COLLECTIONS:
        return set()
    return codes(strings) - (mapped(given.get_data()) if given is not None else set())


EMPTY = (b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapType 2 def\n'
         b'1 begincodespacerange <0000> <FFFF> endcodespacerange\nendcmap end end')


def said(given, missing):
    """a font's ToUnicode map (None: it has none), with U+FFFD for the codes it is missing"""
    data = given.get_data() if given is not None else EMPTY
    rows = [b'<%04X> <FFFD>' % c for c in sorted(missing)]
    groups = [rows[i:i + 100] for i in range(0, len(rows), 100)]           # at most 100 to a group (the CMap format)
    add = b''.join(b'%d beginbfchar\n' % len(g) + b'\n'.join(g) + b'\nendbfchar\n' for g in groups)
    at = data.rfind(b'endcmap')
    need(at >= 0, 'the ToUnicode map of one of its fonts has no end')
    s = DecodedStreamObject()
    s.set_data(data[:at] + add + data[at:])
    return s


def usable(text):
    """is a word of the layer text (see above)"""
    kinds = [unicodedata.category(c) for c in text]
    return not (any(k in ('Cc', 'Cn', 'Cs') for k in kinds)
                or any(k == 'Co' or c == '\ufffd' for c, k in zip(text, kinds)) and not any(k[0] == 'L' for k in kinds))


def of_language(text, lang):
    """has a text a character of a script the language is written in; True where the language is not listed"""
    langs = lang.split('+')
    if any(k not in SCRIPTS for k in langs):
        return True
    scripts = set().union(*(SCRIPTS[k] for k in langs))
    return any(c.isalpha() and unicodedata.name(c, '').split(' ')[0] in scripts for c in text)


def words(pdf, page, lang, get):
    """the words of a page's text layer that are text; get(pdf, page) reads all of them ([{text, ...}]). The codes that
    lead to no character are given U+FFFD in a copy of the page, so that pdftotext itself says which words they are in.
    Unreadable where the text layer cannot be taken apart"""
    reader = PdfReader(pdf)
    try:
        return read_words(reader, pdf, page, lang, get)
    except PyPdfError as e:
        raise Unreadable(f'pypdf: {str(e)[:120]}') from e


def read_words(reader, pdf, page, lang, get):
    fonts, modes = shown(reader.pages[page - 1], reader)
    if any(without_text(f, s) for f, s in fonts.values()):
        copy = PdfWriter()
        copy.add_page(reader.pages[page - 1])
        for f, s in shown(copy.pages[0], copy)[0].values():
            missing = without_text(f, s)
            if missing:
                # _add_object is private to pypdf: on another version of it, run tests/test_text_layer.py first
                f[NameObject('/ToUnicode')] = copy._add_object(said(obj(f.get('/ToUnicode')), missing))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'page.pdf')
            copy.write(path)
            found = get(path, 1)
    else:
        found = get(pdf, page)
    out = [w for w in found if usable(w['text'])]
    if len(out) < len(found):
        print(f'page {page}: {len(found) - len(out)} of the {len(found)} words of the text layer are not text (music signs, or a font '
              'that does not say its characters): left out')
    if out and set(modes) == {INVISIBLE} and not of_language(''.join(w['text'] for w in out), lang):
        print(f'page {page}: the text layer is invisible (OCR laid over an image) and has no character {lang} is written in: '
              'left out, the words are read here')
        return []
    return out
