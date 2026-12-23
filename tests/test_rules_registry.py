"""Stage 2B: every rule is registered with what it rests on (pipeline/rules.py); a registration that lacks any of it
is refused by the program, not by a reviewer."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import rules  # noqa: E402

NAMES = {'first-ending', 'ending-longer', 'order-bound', 'reading-gap', 'other-reading', 'fermata-homr', 'cut-short', 'past-end', 'length-other', 'not-filled', 'drum-rest', 'staff-from-engine', 'join-groups', 'percussion-system', 'several-lines', 'bar-count', 'bar-order', 'image-bar-lines', 'bar-line-gap', 'first-column', 'repeat-sign', 'usual-carried',
         'both-read-length', 'cut-to-metre', 'single-reading-length', 'keyboard-no-cross', 'usual-length', 'homr-silent',
         'undot', 'tenor-octave', 'octave-clef-image', 'clef-vote', 'second-reading', 'length', 'rest-or-notes', 'doubling',
         'fermata-vote', 'silent-bar', 'tie-union', 'slur-new-word', 'chord-tie', 'page-tie', 'voice-lines', 'ottava',
         'line-tie', 'fermata-image', 'repeat-other-side', 'grace-both', 'rest-length', 'breve', 'grace-seen', 'system-key', 'tied-pitch', 'prefer-homr', 'cross-heads', 'octave-vote'}


def test_the_rules_registered_are_the_rules_named_in_the_code():
    assert set(rules.REGISTRY) == NAMES and rules.RULES.keys() == NAMES


GOOD = dict(why='a reason for any score', thresholds=[('gap', 1.5, 'staff spacing', rules.UNMEASURED)],
            reads=['homr'], evidence=['image:ties', 'other-staves'], makes='tie')


@pytest.mark.parametrize('change', [dict(why=''), dict(why='as on p5 of the hymn'), dict(why='as in score 047'),
                                    dict(thresholds=[('gap', 1.5, 'staff spacing', '')]),
                                    dict(thresholds=[('gap', 1.5, 'staff spacing')]), dict(thresholds=[('gap', 'wide', 'x', 'y')]),
                                    dict(reads=['engine']), dict(evidence=['a hunch']), dict(makes='anything')])
def test_a_registration_that_lacks_anything_is_refused(change):
    with pytest.raises(ValueError):
        rules.register('test-rule', **dict(GOOD, **change))
    assert 'test-rule' not in rules.REGISTRY


def test_a_name_is_registered_once():
    with pytest.raises(ValueError):
        rules.register('doubling', **GOOD)


def test_unmeasured_is_a_source_and_a_rule_without_numbers_needs_none():
    rules.register('test-ok', **GOOD)
    rules.register('test-ok-2', **dict(GOOD, thresholds=[]))
    for n in ('test-ok', 'test-ok-2'):
        del rules.REGISTRY[n]


def test_every_registered_number_is_the_one_the_code_uses():
    """the registry is the one place a rule's numbers are written: each is read by rules.value() in the pipeline, and
    every rules.value() names a registered number"""
    import ast
    pipe = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
    used, loose = set(), []
    for f in os.listdir(pipe):
        if f.endswith('.py'):
            for n in ast.walk(ast.parse(open(os.path.join(pipe, f), encoding='utf-8').read())):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'value' \
                        and isinstance(n.func.value, ast.Name) and n.func.value.id == 'rules':
                    if all(isinstance(x, ast.Constant) for x in n.args):
                        used.add(tuple(x.value for x in n.args))
                    else:
                        loose.append(f)
    assert not loose, loose
    assert used == set(rules.VALUES)


def test_a_rule_follows_only_rules_registered_before_it():
    with pytest.raises(ValueError):
        rules.register('test-follows', **dict(GOOD, follows=['no-such-rule']))
    assert rules.REGISTRY['prefer-homr'].follows == ('length', 'rest-or-notes', 'doubling')


def test_every_value_named_as_evidence_is_the_field_of_some_decision():
    """a name in rules.FIELDS that no decision of the code is made under is a slip of the pen"""
    import glob, re
    code = ''.join(open(p, encoding='utf-8').read() for p in glob.glob(os.path.join(os.path.dirname(rules.__file__), '*.py')))
    made = set(re.findall(r"note\([^,()]+, [^,()]+, '([a-z_]+)'", code))                       # decisions.note(obj, rule, field
    made |= set(re.findall(r"\(\('?[a-z-]+'?, '([a-z_]+)', ", code))                              # made.append((rule, field, ...
    made |= set(re.findall(r"made\.append\(\('[a-z-]+', '([a-z_]+)'", code))
    made |= set(re.findall(r"made \+= \[\('[a-z-]+', '([a-z_]+)'", code))                     # made += [(rule, field, ...) for ...]
    made |= set(re.findall(r"\['([a-z_]+)'\] = ", code))                                         # a field a watched rule sets
    assert rules.FIELDS <= made, sorted(rules.FIELDS - made)
    assert all(set(r.evidence) <= rules.EVIDENCE | {e for e in r.evidence if e.startswith('image:')} for r in rules.REGISTRY.values())
