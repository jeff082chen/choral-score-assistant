"""An answer in the user's own words when the model that reads them is not there, answers with an error, or with something else than was asked for: a sentence says so
and names forms that need no model, and what was taken as it stands holds. (It ended in a traceback, and the whole answer was lost.)"""
import http.client, http.server, json, os, sys, threading, urllib.error
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, guide  # noqa: E402
from test_forms_take_effect import SHOWN, drawn  # noqa: E402,F401
ASK = guide.ask         # the real one: the drawn piece takes it away
EMPTY = dict(voices=[], renames=[], reading_options=[], settings={k: '' for k in answer.questions.SETTINGS}, confirmed=False, unclear=[])
content = lambda x: (200, dict(message=dict(content=x if isinstance(x, str) else json.dumps(x))))


@pytest.fixture
def server():
    """a server at the place of Ollama that gives the answers of .replies one after the other (a status and what it sends)"""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length'])); code, body = s.replies.pop(0) if len(s.replies) > 1 else s.replies[0]; s.asked += 1
            data = body if isinstance(body, bytes) else json.dumps(body).encode(); self.send_response(code); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(('127.0.0.1', 0), Handler); s.replies, s.asked = [], 0; s.at = f'http://127.0.0.1:{s.server_port}'
    threading.Thread(target=s.serve_forever, daemon=True).start(); yield s; s.shutdown(); s.server_close()


@pytest.fixture
def say(drawn, monkeypatch, capsys):          # noqa: F811
    monkeypatch.setattr(answer.guide, 'ask', ASK)

    def f(line, host='http://127.0.0.1:9', *more):
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); capsys.readouterr(); drawn.step(answer.main, line, '--host', host, *more)
        return capsys.readouterr().out, json.loads((drawn.root / 'answers.json').read_text())
    return f


OWN = 'the second line is really a tenor'
BAD = {'an error': ((404, dict(error='model "x" not found')), 'answered with an error (404: model "x" not found)'), 'an error in no form': ((500, b'<html>'), 'answered with an error (500: Internal Server Error)'),
       'no JSON': (content('I am sorry, but'), 'gave an answer that cannot be read'), 'cut off': (content('{"voices": [{"voice": "S", '), 'gave an answer that cannot be read'),
       'no message': ((200, dict(done=True)), 'gave an answer that cannot be read'), 'not JSON at all': ((200, b'hello'), 'gave an answer that cannot be read'),
       'a list': (content([]), 'gave an answer that cannot be read'), 'a part left out': (content({k: v for k, v in EMPTY.items() if k != 'unclear'}), 'gave an answer that cannot be read'),
       'another kind of value': (content(dict(EMPTY, unclear='nothing')), 'gave an answer that cannot be read'), 'a kind there is not': (content(dict(EMPTY, voices=[dict(voice='S', kind='whistled', group='')])), 'gave an answer that cannot be read')}


def test_without_a_server_it_is_said_and_nothing_is_changed(say):
    told, kept = say(OWN); line = next(l for l in told.split('\n') if 'NOT ' in l)
    assert f'"{OWN}"' in line and 'cannot be reached now (no Ollama server answers at http://127.0.0.1:9)' in line and 'listed above' not in line and 'run with --go' in line
    assert not kept['confirmed'] and len(kept['unclear']) == 1 and not kept.get('voices') and not kept.get('systems') and 'nothing' in told.split('What this answer changes')[1].split('\n')[1]


@pytest.mark.parametrize('kind', BAD)
def test_an_answer_that_is_none_is_said(say, server, kind):
    reply, why = BAD[kind]; server.replies = [reply]; told, kept = say(OWN, server.at)
    assert server.asked == 1 and told.count('NOT ') == 2 and f'the model that reads other words {why}. Nothing was done' in told and len(kept['unclear']) == 1


def test_no_answer_in_time_is_said(say, server, monkeypatch):
    free = threading.Event(); monkeypatch.setattr(server.RequestHandlerClass, 'do_POST', lambda self: free.wait(20)); told = say(OWN, server.at, '--timeout', '1')[0]; free.set()
    assert 'gave no answer within 1 seconds' in told


@pytest.mark.parametrize('fault, why', [(http.client.IncompleteRead(b'{'), 'cannot be reached now'), (http.client.RemoteDisconnected('x'), 'cannot be reached now'), (urllib.error.URLError(TimeoutError('timed out')), 'gave no answer within 600 seconds')])
def test_a_connection_that_breaks_off_is_said(say, monkeypatch, fault, why):
    def broken(*a, **k):
        raise fault
    monkeypatch.setattr(guide.urllib.request, 'urlopen', broken); assert f'the model that reads other words {why}' in say(OWN)[0]


@pytest.mark.parametrize('line', ['bar 12 is 3 beats long', 'bar 12 note 3 T set G4', 'L1: S+A, T+B', 'repeat 3-6 x3', 'tempo 80', 'leave out bar 12', 'page 2 system 2 has 4 bars'])
def test_what_is_taken_as_it_stands_holds_beside_it(say, line):
    alone, kept = say(line); both, kept_too = say(f'{line}; {OWN}'); said = lambda t: [l for l in t.split('\n') if l and 'NOT ' not in l]
    assert 'NOT ' not in alone and said(both) == said(alone) and both.count('NOT APPLIED') == 1 and f'"{OWN}"' in both and 'is listed above' in both
    drop = lambda d: {k: v for k, v in d.items() if k not in ('said', 'unclear')}; assert drop(kept) == drop(kept_too)


def test_a_model_that_goes_away_after_its_first_answer(say, server):
    server.replies = [content(dict(EMPTY, unclear=['the middle part twice'], voices=[dict(voice='S', kind='instrument', group='')])), (500, dict(error='out of memory'))]
    told, kept = say('S is a violin, the middle part twice', server.at)
    assert 'Read by the model from your own words, not taken as they stand: S: instrument\n' in told
    assert server.asked == 2 and '"the middle part twice" is in no form' in told and '(500: out of memory)' in told and kept['voices']['S']['kind'] == 'instrument' and len(kept['unclear']) == 1


def test_an_answer_of_the_model_is_used_as_before(say, server):
    server.replies = [content(dict(EMPTY, voices=[dict(voice='S', kind='instrument', group='')]))]; told, kept = say('S is a violin', server.at)
    assert 'NOT ' not in told and kept['voices']['S']['kind'] == 'instrument' and server.asked == 1


def test_what_was_left_out_and_counts_as_nothing_said_is_no_error(say, server):
    server.replies = [content(dict({k: v for k, v in EMPTY.items() if k != 'settings'}, voices=[dict(voice='S', kind='instrument')]))]; told, kept = say('S is a violin', server.at)
    assert 'NOT ' not in told and kept['voices']['S']['kind'] == 'instrument'


def test_the_forms_it_names_are_shown_and_need_no_model():
    assert set(answer.AS_IT_STANDS) <= set(SHOWN)           # tried one by one, without the model, in test_forms_take_effect.py
    assert all(f'"{x}"' in answer.not_read('x', 'y', False) for x in answer.AS_IT_STANDS)
