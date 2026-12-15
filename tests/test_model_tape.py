"""The tape of the model's answers (dev/model_tape.py): what was asked once is answered again without the model."""
import json, os, sys, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'))
import model_tape


class Model(BaseHTTPRequestHandler):
    """a model that answers with the number of the call, so no two answers are alike"""
    calls = 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        Model.calls += 1
        data = json.dumps(dict(message=dict(content=str(Model.calls)))).encode()
        self.send_response(200); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)


def running(srv):
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{srv.server_address[1]}'


def ask(host, **body):
    req = urllib.request.Request(host + '/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=10))['message']['content']


def test_what_was_asked_is_answered_again_in_the_order_it_was_asked(tmp_path):
    Model.calls = 0
    model = ThreadingHTTPServer(('127.0.0.1', 0), Model)
    rec = model_tape.server(str(tmp_path), 0, running(model), str(tmp_path / 'misses.jsonl'))
    host = running(rec)
    first = [ask(host, model='m', messages=[dict(role='user', content='which reading?')]),
             ask(host, messages=[dict(role='user', content='which reading?')], model='m'),      # the same, fields in another order
             ask(host, model='m', messages=[dict(role='user', content='what are the words?')])]
    assert first == ['1', '2', '3']
    rec.shutdown(); model.shutdown()
    rep = model_tape.server(str(tmp_path), 0, None, str(tmp_path / 'misses.jsonl'))
    host = running(rep)
    again = [ask(host, model='m', messages=[dict(role='user', content='which reading?')]),
             ask(host, model='m', messages=[dict(role='user', content='which reading?')]),
             ask(host, model='m', messages=[dict(role='user', content='which reading?')]),      # asked a third time: the last answer
             ask(host, model='m', messages=[dict(role='user', content='what are the words?')])]
    assert again == ['1', '2', '2', '3']
    assert Model.calls == 3
    rep.shutdown()


def test_a_question_that_is_not_on_the_tape_is_refused_and_listed(tmp_path):
    rep = model_tape.server(str(tmp_path), 0, None, str(tmp_path / 'misses.jsonl'))
    host = running(rep)
    try:
        ask(host, model='m', messages=[dict(role='user', content='a new question')])
        assert False, 'answered a question it never saw'
    except urllib.error.HTTPError as e:
        assert e.code == 599
    assert json.loads(open(tmp_path / 'misses.jsonl').readline())['kind'] == 'a new question'
    rep.shutdown()
