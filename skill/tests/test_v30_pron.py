"""3.0.0 (rc4 addendum): printed / user romanisations are kept verbatim; the default pronunciation line is an
English-reader respelling derived from the checked IPA (phonetics.py --pron respell|ipa)."""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)
import respell, tailo


def run(*args):
    return subprocess.run([sys.executable] + list(args), capture_output=True, text=True)


def nan(s):
    return respell.respell(tailo.text_ipa(s), 'nan-TW')


def test_taiwanese_respelling_keeps_the_aspiration_contrast():
    # unaspirated p t k ts vs aspirated ph th kh tsh: bp dt gk dz vs p t k ts
    assert nan('pa') == 'bpah' and nan('pha') == 'pah'
    assert nan('ta') == 'dtah' and nan('tha') == 'tah'
    assert nan('ka') == 'gkah' and nan('kha') == 'kah'
    assert nan('tsa') == 'dzah' and nan('tsha') == 'tsah'
    assert nan('ba') == 'bah' and nan('ga') == 'gah'


def test_taiwanese_respelling_vowels_nasals_codas():
    assert nan('thinn') == 'tee(n)'                  # nasal vowel
    assert nan('kah') == "gkah'"                     # glottal coda
    assert nan('tsit') == 'dzeet'                    # unreleased -t stays t
    assert nan('ai') == 'eye' and nan('sai') == 'sigh' and nan('uai') == 'why'
    assert nan('lóng') == 'lawng' and nan('tiong-kan') == 'dtyawng-gkahn'
    assert nan('hn̄g') == 'hng'                      # syllabic nasal
    assert nan('suá-tāng') == 'swah-dtahng'          # hyphenated word -> '-'


def test_generic_ipa_respelling():
    assert respell.respell('ˈɡloː.ri.a') == 'gloh-ree-ah'
    assert respell.respell('ʃa.lom') == 'shah-lohm'
    assert respell.respell('ˈfʁɔɪ.də') == 'froy-duh'


def _job(tmp_path, lyr):
    work = tmp_path / 'work'; work.mkdir()
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work', parts={})))
    (work / 'lyrics_template.json').write_text(json.dumps(lyr))
    return work


def test_printed_romanisation_is_kept_and_respelling_is_the_default_line(tmp_path):
    lyr = {'P1|1|s0': dict(page=1, s=20, band=[0, 1], syllables=[
        dict(x=1, text='天', roman='thinn', hy=False), dict(x=2, text='佮', roman='kah', hy=False)])}
    work = _job(tmp_path, lyr)
    r = run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--romanization', 'tailo')
    assert r.returncode == 0, r.stdout + r.stderr
    out = json.load(open(work / 'lyrics_final.json'))
    syl = out['P1|1|s0']['syllables']
    assert [s['roman'] for s in syl] == ['thinn', 'kah']            # printed Tâi-lô untouched
    assert [s['ipa'] for s in syl] == ['tʰĩ', 'kaʔ']                # IPA kept as the checked source
    assert [s['pron'] for s in syl] == ['tee(n)', "gkah'"] and syl[0]['pron_system'] == 'respell'
    assert out['_meta']['pron'] == 'respell' and out['_meta']['printed_roman_kept']


def test_ipa_line_on_request(tmp_path):
    lyr = {'P1|1|s0': dict(page=1, s=20, band=[0, 1], syllables=[dict(x=1, text='天', roman='thinn', hy=False)])}
    work = _job(tmp_path, lyr)
    run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--romanization', 'tailo', '--pron', 'ipa')
    s = json.load(open(work / 'lyrics_final.json'))['P1|1|s0']['syllables'][0]
    assert s['pron'] == 'tʰĩ' and s['pron_system'] == 'ipa'


def test_user_locked_values_are_not_rewritten(tmp_path):
    lyr = {'P1|1|s0': dict(page=1, s=20, band=[0, 1], syllables=[
        dict(x=1, text='Ky', hy=True, ipa='ki', ipa_status='locked'), dict(x=2, text='ri', hy=True),
        dict(x=3, text='e', hy=False)])}
    work = _job(tmp_path, lyr)
    (work / 'words.json').write_text(json.dumps({'kyrie': 'ki.ri.e'}))
    run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--dict', 'words.json', '--lang', 'la')
    syl = json.load(open(work / 'lyrics_final.json'))['P1|1|s0']['syllables']
    assert syl[0]['ipa'] == 'ki' and syl[0]['ipa_status'] == 'locked'
    assert [s['pron'] for s in syl] == ['kee', 'ree', 'ay']


def test_english_lyrics_get_no_respelling_line(tmp_path):
    lyr = {'P1|1|s0': dict(page=1, s=20, band=[0, 1], syllables=[dict(x=1, text='doo', hy=False)])}
    work = _job(tmp_path, lyr)
    run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--lang', 'en-GB')
    s = json.load(open(work / 'lyrics_final.json'))['P1|1|s0']['syllables'][0]
    assert s['ipa'] == 'du' and s['pron'] == '' and s['pron_system'].startswith('none')
