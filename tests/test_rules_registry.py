"""Stage 2B: every rule is registered with what it rests on (pipeline/rules.py); a registration that lacks any of it
is refused by the program, not by a reviewer."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import rules  # noqa: E402

NAMES = {'answer-same-bar', 'fermata-end-together', 'fermata-every-step', 'fermata-whole-rest', 'fermata-alone', 'fermata-alone-told', 'fermata-answered', 'cut-answered', 'count-answered', 'given-length-ends', 'lines-as-read', 'join-line', 'ossia-read', 'count-left-open', 'repeat-on-its-own', 'fine-again', 'sign-read', 'tie-own-staff', 'ending-start-asked', 'breve-asked', 'breve-answered', 'only-end', 'breve-alone', 'verses-repeated', 'brace-with-words', 'percussion-elsewhere', 'system-cut-doubt', 'solo-printed-over', 'solo-before', 'descant-letter', 'staff-more-elsewhere', 'two-groups', 'name-printed', 'verses-numbered', 'stacked-names', 'keyboard-same-clefs', 'keyboard-same-count', 'keyboard-wordless', 'illustration-aside', 'one-staff-aside', 'roles-carried', 'percussion-clef', 'role-by-place', 'instrument-named', 'solo-told-apart', 'solo-numbered', 'number-alone', 'name-by-layout', 'name-not-credible', 'names-completed', 'names-by-clef', 'name-without-number', 'names-of-the-piece', 'names-in-order', 'names-spread',
         'read-again', 'keyboard-braced', 'direction-order', 'direction-only', 'direction-who', 'note-between', 'own-note-first', 'tied-note-no-line', 'rest-beside', 'bar-rest-beside', 'tie-no-curve', 'rest-asked', 'first-ending', 'ending-longer', 'order-bound', 'reading-gap', 'other-reading', 'fermata-homr', 'cut-short', 'past-end', 'length-other', 'not-filled', 'drum-rest', 'staff-from-engine', 'join-groups', 'percussion-system', 'several-lines', 'bar-count', 'bar-order', 'image-bar-lines', 'bar-line-gap', 'first-column', 'repeat-sign', 'usual-carried', 'clef-other-systems', 'octave-answered', 'octave-clef-ask', 'voice-or-instrument',
         'both-read-length', 'cut-to-metre', 'single-reading-length', 'keyboard-no-cross', 'usual-length', 'homr-silent',
         'undot', 'tenor-octave', 'octave-clef-image', 'clef-vote', 'second-reading', 'length', 'rest-or-notes', 'doubling',
         'fermata-vote', 'silent-bar', 'tie-union', 'slur-new-word', 'chord-tie', 'page-tie', 'voice-lines', 'ottava',
         'line-tie', 'fermata-image', 'repeat-other-side', 'repeat-end-unseen', 'grace-both', 'rest-length', 'breve', 'grace-seen', 'tie-over-grace', 'system-key', 'tied-pitch', 'prefer-homr', 'cross-heads', 'octave-vote'}


def test_the_rules_registered_are_the_rules_named_in_the_code():
    assert set(rules.REGISTRY) == NAMES and rules.RULES.keys() == NAMES


GOOD = dict(why='a reason for any score', thresholds=[('gap', 1.5, 'staff spacing', rules.UNMEASURED)],
            reads=['homr'], evidence=['image:ties', 'other-staves'], makes='tie')


@pytest.mark.parametrize('change', [dict(why=''), dict(why='as on p5 of the hymn'), dict(why='as in score 047'),
                                    dict(thresholds=[('gap', 1.5, 'staff spacing', '')]),
                                    dict(thresholds=[('gap', 1.5, 'staff spacing')]), dict(thresholds=[('gap', 'wide', 'x', 'y')]),
                                    dict(reads=['engine']), dict(evidence=['a hunch']), dict(makes='anything'), dict(off=' '), dict(off=True)])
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


def test_a_rule_registered_as_off_is_used_only_when_asked_for():
    off = {r.name for r in rules.REGISTRY.values() if r.off}
    assert 'rest-asked' in off and 'doubling' not in off
    assert rules.not_in_use({}) == off
    assert rules.not_in_use(dict(CSA_USE_RULES='rest-asked')) == off - {'rest-asked'}
    assert rules.not_in_use(dict(CSA_SKIP_RULES='doubling,undot')) == off | {'doubling', 'undot'}
    assert rules.not_in_use(dict(CSA_SKIP_RULES='doubling', CSA_USE_RULES='doubling')) == off | {'doubling'}     # left out wins
    for name in ('CSA_SKIP_RULES', 'CSA_USE_RULES'):
        with pytest.raises(AssertionError):
            rules.not_in_use({name: 'no-such-rule'})


def test_the_rules_in_use_are_worked_out_from_the_environment():
    import subprocess
    said = lambda **env: subprocess.run([sys.executable, '-c', "import rules; print(rules.on('rest-asked'), rules.on('doubling'))"], capture_output=True, text=True,
                                        env=dict({k: v for k, v in os.environ.items() if not k.startswith('CSA_')}, PYTHONPATH=os.path.dirname(rules.__file__), **env)).stdout.split()
    assert said() == ['False', 'True'] and said(CSA_USE_RULES='rest-asked') == ['True', 'True'] and said(CSA_SKIP_RULES='doubling') == ['False', 'False']


@pytest.mark.parametrize('bad', [('names', ('a',)), ('names', ('a',), ''), ('', ('a',), 'seen'), ('names', (), 'seen'), ('names', 'abc', 'seen')])
def test_a_list_of_words_without_words_or_without_a_source_is_refused(bad):
    with pytest.raises(ValueError):
        rules.register('test-rule', **dict(GOOD, words=[bad]))
    assert 'test-rule' not in rules.REGISTRY


def test_every_registered_list_of_words_is_the_one_the_code_uses():
    import names_over, playing_order
    of = lambda rule: {k: '|'.join(v) for (r, k), v in rules.WORDS.items() if r == rule}
    who, order, only = of('direction-who'), of('direction-order'), of('direction-only')
    assert {r for r, _ in rules.WORDS} == {'direction-who', 'direction-order', 'direction-only', 'solo-printed-over', 'instrument-named', 'count-left-open', 'repeat-on-its-own', 'ossia-read'}        # the last: tests/test_staff_hints.py
    assert dict(names_over._NAMES) == {k: v for k, v in who.items() if k not in ('beside', 'of its own')} and len(who) == 8
    assert all(f'(?P<{k}>{v})' in names_over._WORD.pattern for k, v in names_over._NAMES)
    assert f"(?:{who['beside']})*$" in names_over._WITH.pattern and names_over.SHORT == set(who['of its own'].split('|'))
    assert f"({order.pop('numbers')})" in playing_order.TIMES_WORDS.pattern and f"({order.pop('nth')})" in playing_order.TIMES_WORDS.pattern
    assert f"({order.pop('jumps')})" in playing_order.JUMP_WORDS.pattern and f"({order.pop('jumps, first letter lost')})" in playing_order.JUMP_CUT.pattern
    assert f"({order.pop('jumps, written out')})" in playing_order.JUMP_ALONE.pattern and not order
    assert f"(?P<n>{only.pop('before')})" in playing_order.ONLY_WORDS.pattern and f"(?P<m>{only.pop('after')})" in playing_order.ONLY_WORDS.pattern
    source = {w[0]: w[2] for w in rules.REGISTRY['direction-only'].words}; kinds = {k.replace(', unverified', '') for k in only if k != 'nth'}
    assert kinds == {k for k, _ in playing_order.MORE_WORDS} and all(('UNVERIFIED' in source[k]) == (k.endswith('unverified') or k == 'nth') for k in only)
