"""The words of a text layer that are text (pipeline/text_layer.py), on small PDFs made here and read with the real
pdftotext: judged by what the PDF records, never by whether a word looks like one."""
import os, re, shutil, sys
import pytest
from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, TextStringObject)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import lyrics_detect, text_layer

pytestmark = pytest.mark.skipif(not shutil.which('pdftotext'), reason='pdftotext is not installed')
N = NameObject


def stream(data, **more):
    s = DecodedStreamObject(); s.set_data(data)
    for k, v in more.items():
        s[N('/' + k)] = v
    return s


def cmap(*pairs, ranges=()):
    rows = lambda word, rs: (b'%d begin%s\n' % (len(rs), word) + b''.join(rs) + b'end%s\n' % word) if rs else b''
    return (b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapType 2 def\n'
            b'1 begincodespacerange <0000> <FFFF> endcodespacerange\n'
            + rows(b'bfchar', [b'<%04X> <%s>\n' % (c, t.encode('utf-16-be').hex().encode()) for c, t in pairs])
            + rows(b'bfrange', [b'<%04X> <%04X> <%04X>\n' % r for r in ranges]) + b'endcmap end end')


def font(w, to=None, ordering='Identity', encoding='/Identity-H'):
    """a composite font not embedded; to: its ToUnicode map (bytes), a name, or None"""
    d = DictionaryObject({N('/Type'): N('/Font'), N('/Subtype'): N('/CIDFontType0'), N('/BaseFont'): N('/Test'), N('/DW'): NumberObject(600),
                          N('/CIDSystemInfo'): DictionaryObject({N('/Registry'): TextStringObject('Adobe'), N('/Ordering'): TextStringObject(ordering),
                                                                 N('/Supplement'): NumberObject(0)})})
    f = DictionaryObject({N('/Type'): N('/Font'), N('/Subtype'): N('/Type0'), N('/BaseFont'): N('/Test'), N('/Encoding'): N(encoding),
                          N('/DescendantFonts'): ArrayObject([w._add_object(d)])})
    if to is not None:
        f[N('/ToUnicode')] = N(to) if isinstance(to, str) else w._add_object(stream(to))
    return f


def simple():
    return DictionaryObject({N('/Type'): N('/Font'), N('/Subtype'): N('/Type1'), N('/BaseFont'): N('/Helvetica')})


def pdf(tmp_path, content, fonts, form=None):
    """a page of the content, its fonts made by fonts(writer); form: the content put in a form the page draws"""
    w = PdfWriter(); page = w.add_blank_page(400, 200)
    res = DictionaryObject({N('/Font'): DictionaryObject({N('/' + k): w._add_object(f) for k, f in fonts(w).items()})})
    if form is not None:
        x = stream(form, Type=N('/XObject'), Subtype=N('/Form'), Resources=res,
                   BBox=ArrayObject([NumberObject(v) for v in (0, 0, 400, 200)]))
        res = DictionaryObject({N('/XObject'): DictionaryObject({N('/X'): w._add_object(x)})})
    page[N('/Resources')] = res
    page[N('/Contents')] = w._add_object(stream(content))
    path = str(tmp_path / 'x.pdf'); w.write(path)
    return path


def read(path, lang='eng'):
    info = dict(crop=[0, 0, 400, 200], rotate=0, img_w=400)
    return [x['text'] for x in lyrics_detect.pdf_words(dict(pdf=path), 1, info, lang)]


def at(y, codes, name='F', extra=b''):
    return b'BT ' + extra + b' /%s 20 Tf 20 %d Td <%s> Tj ET\n' % (name.encode(), y, b''.join(b'%04X' % c for c in codes))


PLAIN = b'BT /P 20 Tf 20 50 Td (sung) Tj ET\n'
ABC = [(1, 'l'), (2, 'a'), (3, 'r')]


@pytest.mark.parametrize('to', [None, cmap(), cmap((9, 'z'))], ids=['no map', 'an empty map', 'a map of none of the codes shown'])
def test_a_font_that_leads_to_no_character_gives_no_words_and_the_other_font_does(tmp_path, to, capsys):
    path = pdf(tmp_path, at(150, [40, 41]) + PLAIN, lambda w: dict(F=font(w, to), P=simple()))
    assert read(path) == ['sung'] and '1 of the 2 words' in capsys.readouterr().out


def test_a_map_of_part_of_the_codes_is_judged_code_by_code(tmp_path):
    # the boundary: the codes with an entry stay text; a code without one is a character without text - a ligature
    # beside letters, left out where it stands alone
    path = pdf(tmp_path, at(150, [1, 2]) + at(100, [38, 2, 1]) + at(50, [38]), lambda w: dict(F=font(w, cmap(*ABC))))
    assert read(path) == ['la', '\ufffdal']


def test_the_codes_of_a_range_have_an_entry(tmp_path):
    path = pdf(tmp_path, at(150, [5, 6, 7]), lambda w: dict(F=font(w, cmap(ranges=[(5, 7, 0x61)]))))
    assert read(path) == ['abc']


def test_what_leads_to_characters_without_a_map_is_left_alone():
    w = PdfWriter(); shown = [b'\x00\x28']
    assert text_layer.without_text(font(w), shown) == {40}
    for f in (font(w, ordering='Japan1'), font(w, ordering='CNS1'), font(w, '/Identity-H'), font(w, encoding='/UniJIS-UTF16-H'), simple()):
        assert text_layer.without_text(f, shown) == set()


def test_a_private_use_character_alone_is_no_word_and_beside_letters_a_ligature(tmp_path):
    to = cmap(*ABC, (4, '\ue0a4'), (5, '\ue061'))
    assert read(pdf(tmp_path, at(150, [4]) + at(100, [5, 2, 3]), lambda w: dict(F=font(w, to)))) == ['\ue061ar']


def test_a_space_mapped_to_a_tab_does_not_cost_the_words_beside_it(tmp_path):
    got = read(pdf(tmp_path, at(150, [1, 2, 6, 3, 2]), lambda w: dict(F=font(w, cmap(*ABC, (6, '\t'))))))
    assert ''.join(got).replace('\t', '') == 'lara'


@pytest.mark.parametrize('text, is_text', [('la', True), ('愛', True), ('12', True), ('-', True), ('\x05', False), ('l\x05a', False),
                                           ('\ue0a4', False), ('\ufffd', False), ('\ufffd12', False), ('\ufffdnal', True), ('\u0378a', False)])
def test_usable(text, is_text):
    assert text_layer.usable(text) is is_text


INVISIBLE = b'BT 3 Tr /P 20 Tf 20 150 Td (kyrie) Tj ET\n'


def test_an_invisible_layer_without_a_character_of_the_language_is_left_out(tmp_path, capsys):
    path = pdf(tmp_path, INVISIBLE, lambda w: dict(P=simple()))
    assert read(path, 'eng') == read(path, 'chi_tra+eng') == read(path, 'xyz') == ['kyrie']
    assert 'invisible' not in capsys.readouterr().out
    assert read(path, 'chi_tra') == read(path, 'jpn') == [] and 'the text layer is invisible' in capsys.readouterr().out


def test_a_page_with_visible_text_keeps_its_layer_in_any_language(tmp_path):
    path = pdf(tmp_path, b'q ' + INVISIBLE + b' Q ' + PLAIN, lambda w: dict(P=simple()))
    assert read(path, 'chi_tra') == ['kyrie', 'sung']


def test_japanese_is_han_or_either_kana():
    assert all(text_layer.of_language(t, 'jpn') for t in ('愛', 'あ', 'ア')) and not text_layer.of_language('la 12', 'jpn')
    assert not text_layer.of_language('あ', 'chi_tra') and not text_layer.of_language('愛', 'eng')


def test_text_drawn_by_a_form_is_seen(tmp_path):
    path = pdf(tmp_path, b'q /X Do Q', lambda w: dict(F=font(w), P=simple()), form=at(150, [40, 41]) + PLAIN)
    assert read(path) == ['sung']
    assert read(pdf(tmp_path, b'q 3 Tr /X Do Q', lambda w: dict(P=simple()), form=PLAIN), 'chi_tra') == []


def test_a_simple_font_never_goes_by_its_encoding_name():
    f = simple(); f[N('/Encoding')] = N('/Identity-H')
    assert text_layer.without_text(f, [b'\x00\x28']) == set()


def test_the_rendering_mode_goes_back_with_the_graphics_state(tmp_path):
    path = pdf(tmp_path, b'3 Tr q 0 Tr Q ' + PLAIN, lambda w: dict(P=simple()))
    assert read(path, 'chi_tra') == []


def test_a_layer_of_neither_of_two_languages_is_left_out(tmp_path):
    assert read(pdf(tmp_path, INVISIBLE, lambda w: dict(P=simple())), 'chi_tra+jpn') == []


def test_every_code_without_an_entry_is_said_however_many():
    data = text_layer.said(stream(cmap(*ABC)), set(range(300, 450))).get_data()
    assert text_layer.mapped(data) == {1, 2, 3} | set(range(300, 450)) and data.count(b'<FFFD>') == 150
    assert [int(n) for n in re.findall(rb'(\d+) beginbfchar', data)] == [3, 100, 50]           # the CMap format: at most 100


def test_a_form_that_draws_itself_is_walked_once(tmp_path):
    from pypdf import PdfReader
    r = PdfReader(pdf(tmp_path, b'/X Do', lambda w: dict(P=simple()), form=PLAIN + b'/X Do'))
    page = r.pages[0]
    x = page['/Resources']['/XObject'].raw_get('/X')
    x.get_object()['/Resources'][N('/XObject')] = DictionaryObject({N('/X'): x})
    assert text_layer.shown(page, r)[1] == {0: 4}
