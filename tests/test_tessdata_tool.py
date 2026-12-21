"""dev/tessdata.py: a language file is kept only where it is the one the manifest (or the pinned commit) names."""
import hashlib, importlib.util, json, os, types
import pytest
spec = importlib.util.spec_from_file_location('tessdata', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev', 'tessdata.py'))
td = importlib.util.module_from_spec(spec); spec.loader.exec_module(td)


@pytest.fixture
def man(tmp_path, monkeypatch):
    m = tmp_path / 'tessdata.json'
    m.write_text(json.dumps(dict(commit='c0ffee', repo='x/y', files=dict(
        fra={'sha256': hashlib.sha256(b'french').hexdigest(), 'from': 'tessdata_best'},
        eng={'sha256': hashlib.sha256(b'eng').hexdigest(), 'from': 'tesseract (Homebrew)'}))))
    monkeypatch.setattr(td, 'MANIFEST', str(m))
    return m


def serve(monkeypatch, content):
    def download(commit, lang, to):
        open(to + '.part', 'wb').write(content[lang]); return to + '.part'
    monkeypatch.setattr(td, 'download', download)


def test_a_fetched_file_is_kept_where_its_sha256_is_the_manifests(man, tmp_path, monkeypatch):
    serve(monkeypatch, dict(fra=b'french'))
    td.fetch(types.SimpleNamespace(dir=str(tmp_path / 'd'), langs=['fra']))
    assert (tmp_path / 'd' / 'fra.traineddata').read_bytes() == b'french'


def test_a_fetched_file_that_differs_is_not_kept(man, tmp_path, monkeypatch):
    serve(monkeypatch, dict(fra=b'something else'))
    with pytest.raises(SystemExit):
        td.fetch(types.SimpleNamespace(dir=str(tmp_path / 'd'), langs=['fra']))
    assert os.listdir(tmp_path / 'd') == []


def test_a_copied_file_is_not_downloaded_and_a_language_not_in_the_manifest_is_refused(man, tmp_path, monkeypatch):
    serve(monkeypatch, dict(eng=b'eng'))
    for lang in ('eng', 'jpn'):
        with pytest.raises(SystemExit):
            td.fetch(types.SimpleNamespace(dir=str(tmp_path / 'd'), langs=[lang]))


def test_check_says_which_files_are_missing_or_differ(man, tmp_path, capsys):
    d = tmp_path / 'd'; d.mkdir(); (d / 'eng.traineddata').write_bytes(b'eng'); (d / 'fra.traineddata').write_bytes(b'x')
    with pytest.raises(SystemExit) as e:
        td.check(types.SimpleNamespace(dir=str(d), langs=[]))
    assert e.value.code == 1 and capsys.readouterr().out.splitlines() == ['eng: ok', 'fra: DIFFERS']


def test_git_object_id_is_the_one_git_gives(tmp_path):
    p = tmp_path / 'f'; p.write_bytes(b'hello\n')
    assert td.git_blob(str(p)) == 'ce013625030ba8dba906f756967f9e9ca394464a'


def test_configs_are_copied_and_checked(man, tmp_path, capsys):
    src = tmp_path / 'src'
    for sub in ('configs', 'tessconfigs'):
        (src / sub).mkdir(parents=True)
    (src / 'configs' / 'tsv').write_text('tessedit_create_tsv 1\n'); (src / 'tessconfigs' / 'batch').write_text('x\n')
    d = tmp_path / 'd'; d.mkdir()
    for lang, b in (('eng', b'eng'), ('fra', b'french')):
        (d / f'{lang}.traineddata').write_bytes(b)
    td.configs(types.SimpleNamespace(dir=str(d), source=str(src), note='tesseract'))
    with pytest.raises(SystemExit) as e:
        td.check(types.SimpleNamespace(dir=str(d), langs=[]))
    assert e.value.code == 0                                    # every file the one the manifest names
    (d / 'configs' / 'tsv').write_text('changed\n')
    with pytest.raises(SystemExit) as e:
        td.check(types.SimpleNamespace(dir=str(d), langs=[]))
    assert e.value.code == 1
    assert 'configs/tsv: DIFFERS' in capsys.readouterr().out
