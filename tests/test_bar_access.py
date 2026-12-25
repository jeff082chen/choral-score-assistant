"""Stage 2A: outside the modules that make and adopt the readings, a bar's readings (a, h) and its adopted events are
read only through pipeline/bars.py. A static check: any ['a'], ['h'], ['events'] or .get of them in another module
fails here, unless it is on something that is not a bar of fused.json, listed below with what it is."""
import ast, os

PIPELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
# the modules that make the readings, adopt a version and correct it (grace_check.py left this list in stage 2A step 3:
# it sets the adopted events, which is not a read)
ALLOWED = {'fuse.py', 'corrections.py', 'readings.py', 'bars.py'}
# (module, the expression subscripted, the key) that are not bars of fused.json
NOT_BARS = {
    ('voices.py', 'c', 'a'): "an ink component of the page image: its area",
    ('voices.py', 'c', 'h'): "an ink component of the page image: its height",
    ('voices.py', 'nt', 'h'): "a notehead's ink component: its height",
    ('voices.py', 'hd', 'h'): "a notehead's ink component: its height",
    ('voices.py', 'b', 'h'): "the lower of two ink components (a hairpin's ends): its height",
    ('evaluate.py', 'm', 'events'): "a bar of the reference score read from its MusicXML (mxl.py)",
    ('evaluate.py', 'gm[bar0 + c]', 'events'): "a bar of the reference score read from its MusicXML (mxl.py)",
    ('evaluate_lyrics.py', 'm', 'events'): "a bar of the reference score read from its MusicXML (mxl.py)",
    ('reread.py', 'r', 'events'): "homr's reading of one staff of a system read once more (readings.homr_in)",
    ('mxl.py', 'mm', 'events'): "the bar mxl.py is building from a MusicXML file",
}
KEYS = {'a', 'h', 'events'}


def reads(path):
    tree = ast.parse(open(path, encoding='utf-8').read())
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and isinstance(n.slice, ast.Constant) and n.slice.value in KEYS:
            yield n.lineno, ast.unparse(n.value), n.slice.value
        elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'get' and n.args
              and isinstance(n.args[0], ast.Constant) and n.args[0].value in KEYS):
            yield n.lineno, ast.unparse(n.func.value), n.args[0].value


def test_bars_are_read_through_bars_py():
    found = []
    for f in sorted(os.listdir(PIPELINE)):
        if f.endswith('.py') and f not in ALLOWED:
            found += [f'{f}:{line} {what}[{key!r}]' for line, what, key in reads(os.path.join(PIPELINE, f))
                      if (f, what, key) not in NOT_BARS]
    assert not found, 'read through bars.reading / bars.adopted:\n' + '\n'.join(found)


def test_every_exception_is_still_there():
    """an entry of NOT_BARS that matches nothing any more is taken out, so that the list stays what it says"""
    seen = {(f, what, key) for f in os.listdir(PIPELINE) if f.endswith('.py') and f not in ALLOWED
            for _, what, key in reads(os.path.join(PIPELINE, f))}
    assert not set(NOT_BARS) - seen, set(NOT_BARS) - seen
