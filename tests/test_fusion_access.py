"""Stage 2A step 3: work/fused.json has one writer (fuse.py) and is read only through bars.py: rules() by the steps
that run before grace_check.py, fusion() (the model's changes merged in, work/adopted.json: the grace notes it saw) by grace_check's own record
and every step after it. Which module uses which is fixed here, so that a step before the model cannot be wired to
an earlier run's answers by mistake."""
import ast, os

PIPELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
RULES = {'percussion.py', 'kept.py', 'voices.py', 'answer.py', 'questions.py', 'grace_check.py', 'run.py', 'reread.py'}   # before the model
FUSION = {'export.py', 'review.py', 'lyrics.py', 'annotate.py', 'guide.py', 'roman.py', 'run.py'}  # after it
# 'fused.json' written out elsewhere: fuse.py's output path; run.py's step table (what the steps read and write) and
# its check that a piece has been fused
NAMED = {'bars.py', 'fuse.py', 'run.py'}


def calls(tree):
    return {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Name) and n.func.value.id == 'BAR' and n.func.attr in ('rules', 'fusion')}


def test_each_step_reads_the_fusion_of_its_place_in_the_run():
    seen = {}
    for f in sorted(os.listdir(PIPELINE)):
        if f.endswith('.py'):
            seen[f] = calls(ast.parse(open(os.path.join(PIPELINE, f), encoding='utf-8').read()))
    assert {f for f, c in seen.items() if 'rules' in c} == RULES
    assert {f for f, c in seen.items() if 'fusion' in c} == FUSION
    assert seen['grace_check.py'] == {'rules'}         # it starts from fuse.py's fusion and writes the record


def test_no_module_but_bars_opens_fused_json():
    named = set()
    for f in sorted(os.listdir(PIPELINE)):
        if f.endswith('.py'):
            tree = ast.parse(open(os.path.join(PIPELINE, f), encoding='utf-8').read())
            doc = {id(d.body[0].value) for d in [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
                   if d.body and isinstance(d.body[0], ast.Expr)}
            if any(isinstance(n, ast.Constant) and n.value == 'fused.json' and id(n) not in doc for n in ast.walk(tree)):
                named.add(f)
    assert named == NAMED
