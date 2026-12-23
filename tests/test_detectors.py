"""The detectors' registration (rules.DETECTORS) against the code itself, read as text: each function of
page_image.py is registered or named a helper, each registration names a function that exists, the numbers and
images it declares are the ones the function uses, and the rules that read a detector say so."""
import ast, os, re, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import rules

PIPE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
HELPERS = {'crop_of'}          # page_image functions that measure nothing on the page
# a parameter's name -> the image it is: the page as it is, the page binarised, where the staves are
IMAGES = {'b': 'binary', 'gray': 'gray', 'img': 'gray', 'binimg': 'binary', 'staves': 'staves', 'sts': 'staves', 'st': 'staves',
          'staff_rows': 'staves'}
# the other parameters a detector takes: a place on the page and its scale, and how a test is put
PLACES = {'next_top', 'clear', 'x', 'y', 'sp', 'spacing', 'top', 'bottom', 'xa', 'xb', 'x_from', 'onward', 'reach'}
SAID = {'said'}         # a list the detector writes into what it found it cannot be sure of: no input


def tree(module):
    return ast.parse(open(os.path.join(PIPE, module + '.py'), encoding='utf-8').read())


def module_values(t):
    """the module's named numbers: NAME = number, and NAME, NAME = number, number"""
    out = {}
    for n in t.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant):
            out[n.targets[0].id] = n.value.value
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Tuple) and isinstance(n.value, ast.Tuple):
            out.update((a.id, b.value) for a, b in zip(n.targets[0].elts, n.value.elts) if isinstance(b, ast.Constant))
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Tuple):
            out.update((f'{n.targets[0].id}_{"from" if i == 0 else "to"}', e.value) for i, e in enumerate(n.value.elts))
    return out


def used(module, name):
    """what the function and the functions of its module it calls use: its numbers written out (0 and 1, an index,
    the 2 of a square or a half left aside), the module's named numbers, and rules.value(rule, name)"""
    t = tree(module)
    fns = {f.name: f for f in t.body if isinstance(f, ast.FunctionDef)}
    named = module_values(t)
    todo, seen, numbers, names, values = [name], set(), set(), set(), set()
    while todo:
        f = fns[todo.pop()]
        if f.name in seen:
            continue
        seen.add(f.name)
        skip = set()
        for n in ast.walk(f):
            if isinstance(n, ast.Subscript):
                for m in [n.slice] + (list(n.slice.elts) if isinstance(n.slice, ast.Tuple) else []):
                    if isinstance(m, ast.Constant):
                        skip.add(id(m))
            if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Pow, ast.Div)) and isinstance(n.right, ast.Constant) \
                    and n.right.value == 2:
                skip.add(id(n.right))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in fns:
                todo.append(n.func.id)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'value' \
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == 'rules':
                values.add(tuple(x.value for x in n.args))
            if isinstance(n, ast.Name):
                names |= {k for k in named if k == n.id or k.startswith(n.id + '_')}
        for n in ast.walk(f):
            if isinstance(n, ast.Constant) and type(n.value) in (int, float) and n.value not in (0, 1) and id(n) not in skip:
                numbers.add(n.value)
    return numbers, {k: named[k] for k in names}, values, fns[name]


def test_each_function_of_page_image_is_a_detector_or_a_helper():
    t = tree('page_image')
    own = {f.name for f in t.body if isinstance(f, ast.FunctionDef)}
    registered = {d.function.split('.')[1] for d in rules.DETECTORS.values() if d.function.startswith('page_image.')}
    assert own == registered | HELPERS, sorted(own ^ (registered | HELPERS))


@pytest.mark.parametrize('name', sorted(rules.DETECTORS))
def test_a_detector_declares_what_its_code_uses(name):
    d = rules.DETECTORS[name]
    module, fn = d.function.split('.')
    numbers, named, values, f = used(module, fn)
    declared = {t[0]: t[1] for t in d.thresholds}
    # every named number of the module it uses is declared under its name, with its value
    for k, v in named.items():
        assert declared.get(k) == v, (name, k, v, declared.get(k))
    # the numbers written out are those declared, no more and no fewer
    written = {v for k, v in declared.items() if k not in named}
    assert numbers == written, (name, sorted(numbers - written), sorted(written - numbers))
    # rules.value: a number of the detector's or of a rule that uses it
    mine = {(u, t[0]) for u in d.used_by if u in rules.REGISTRY for t in rules.REGISTRY[u].thresholds}
    assert values <= mine, (name, sorted(values - mine))
    # the images it reads are its parameters
    params = [a.arg for a in f.args.args + f.args.kwonlyargs] + [a.arg for a in (f.args.vararg, f.args.kwarg) if a]
    unknown = [a for a in params if a not in IMAGES and a not in PLACES and a not in SAID]
    assert not unknown, (name, 'parameters neither an image nor a place', unknown)
    assert set(d.reads) == {IMAGES[a] for a in params if a in IMAGES}, (name, d.reads)


def test_each_rule_that_notes_a_detector_names_it_as_evidence():
    """a decision noted with image:<name> among what it came from is made by a rule whose evidence names it"""
    code = ''.join(open(os.path.join(PIPE, f), encoding='utf-8').read() for f in os.listdir(PIPE) if f.endswith('.py') and f != 'rules.py')
    noted = re.findall(r"\('([a-z-]+)', '[a-z_]+', [^\n]*?\(([^()]*'image:[a-z-]+'[^()]*)\)", code)
    assert noted
    for rule, sources in noted:
        for det in re.findall(r"'image:([a-z-]+)'", sources):
            assert det in rules.DETECTORS, (rule, det)
            assert 'image:' + det in rules.REGISTRY[rule].evidence, (rule, det)


def test_a_rule_naming_an_unknown_detector_is_refused():
    rules.register('test-detector', 'a test', thresholds=[], reads=[], evidence=['image:no-such'], makes='mark')
    try:
        with pytest.raises(ValueError):
            rules.check_detectors()
    finally:
        del rules.REGISTRY['test-detector']
    rules.check_detectors()


def test_a_detector_is_registered_whole():
    good = dict(function='page_image.cross_head', what='a test', thresholds=[], reads=['gray'], used_by=['fuse_page'])
    for bad in (dict(function='cross_head'), dict(reads=['paper']), dict(reads=[]), dict(used_by=[]),
                dict(thresholds=[('x', 1, 'staff spacing')]), dict(what=' ')):
        with pytest.raises(ValueError):
            rules.detector('test-detector', **dict(good, **bad))
    with pytest.raises(ValueError):
        rules.detector('barlines', **good)
    assert 'test-detector' not in rules.DETECTORS
