"""Stage 1 (c): every JSON file of the pipeline is written all or nothing (pipeline/jsonio.py)."""
import glob, json, os, re, stat, sys

import pytest

PIPE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
sys.path.insert(0, PIPE)
from jsonio import dump_atomic  # noqa: E402


class Unwritable:
    pass


def test_a_failure_in_the_middle_of_writing_leaves_the_file_as_it_was_and_no_temporary_file(tmp_path):
    path = tmp_path / 'fused.json'
    path.write_text('{"before": 1}')
    half = {'a': list(range(5000)), 'z': Unwritable()}      # json.dump has written part of the text when it fails
    with pytest.raises(TypeError):
        dump_atomic(half, str(path), ensure_ascii=False)
    assert path.read_text() == '{"before": 1}'
    assert os.listdir(tmp_path) == ['fused.json']


def test_a_failure_on_a_new_file_leaves_nothing(tmp_path):
    with pytest.raises(TypeError):
        dump_atomic({'z': Unwritable()}, str(tmp_path / 'new.json'))
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize('how', [{}, dict(ensure_ascii=False), dict(ensure_ascii=False, indent=1), dict(indent=1),
                                 dict(ensure_ascii=False, indent=1, default=str)])
def test_the_file_is_what_json_dump_to_an_open_file_writes(tmp_path, how):
    obj = {'name': 'Sopran ä 女高音', 'bars': [1, 2.5, None, True], 'x': Unwritable} if how.get('default') else \
          {'name': 'Sopran ä 女高音', 'bars': [1, 2.5, None, True]}
    json.dump(obj, open(tmp_path / 'plain.json', 'w'), **how)
    dump_atomic(obj, str(tmp_path / 'atomic.json'), **how)
    assert (tmp_path / 'plain.json').read_bytes() == (tmp_path / 'atomic.json').read_bytes()
    mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)
    assert mode(tmp_path / 'plain.json') == mode(tmp_path / 'atomic.json')


def test_no_step_writes_json_into_an_open_file_any_more():
    left = [f'{os.path.basename(p)}:{i}' for p in glob.glob(os.path.join(PIPE, '*.py')) if not p.endswith('jsonio.py')
            for i, line in enumerate(open(p), 1) if re.search(r'json\.dump\((?!s\b)', line) and 'common.py' not in p]
    assert not left, left


def test_the_old_writer_of_common_goes_through_jsonio_and_writes_the_same_bytes(tmp_path):
    """common.write_json_atomic: utf-8, ensure_ascii=False, default=_json_default, its folder made; as it wrote
    before it called dump_atomic"""
    import numpy as np
    from common import write_json_atomic, _json_default
    obj = {'name': 'Sopran ä 女高音', 'n': np.int64(3), 'x': np.float32(0.5), 'a': np.arange(3)}
    write_json_atomic(str(tmp_path / 'new' / 'a.json'), obj, indent=1)
    with open(tmp_path / 'b.json', 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=_json_default)
    assert (tmp_path / 'new' / 'a.json').read_bytes() == (tmp_path / 'b.json').read_bytes()
    mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)
    assert mode(tmp_path / 'new' / 'a.json') == mode(tmp_path / 'b.json')


def test_the_umask_is_read_once_when_jsonio_is_loaded():
    import jsonio
    mask = os.umask(0); os.umask(mask)
    assert jsonio.UMASK == mask
    src = open(jsonio.__file__).read()
    assert src.count('os.umask(') == 2          # the two calls at load time, none in dump_atomic
