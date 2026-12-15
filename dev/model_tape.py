#!/usr/bin/env python3
"""Keep every question the pipeline puts to the local model, with the model's answer, and answer the same questions
again later without the model.

  model_tape.py record TAPE [--upstream http://127.0.0.1:11434] [--port 11500]
      stands between the pipeline and Ollama: run the pipeline with --host http://127.0.0.1:11500. Every request
      to /api/chat is passed on and written to TAPE/<sha256 of the request>.json with what came back.
  model_tape.py replay TAPE [--port 11500] [--misses FILE]
      answers from TAPE alone. A request that is not on the tape gets HTTP 599 and is listed in FILE (default
      TAPE/misses.jsonl): after a change that should alter nothing, one miss means a question (its wording, its
      picture, its options) is no longer the same.
  model_tape.py list TAPE          how many questions of each kind are on the tape

Nothing in pipeline/ knows of this: it is the model's address that changes. The request is kept whole (prompt,
pictures, options, schema), so a tape of the user's scores stays outside the repository.
The same request asked several times is kept once per time it was asked and replayed in that order (the last
answer again after that): a model at temperature 0 need not answer the same twice.
"""
import argparse, collections, hashlib, json, os, sys, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def key(body):
    """the name a request is kept under: the same for the same question whatever the order of its fields"""
    return hashlib.sha256(json.dumps(json.loads(body), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def kind(req):
    """a rough name for the sort of question, for the listing: the first words of its prompt"""
    msgs = req.get('messages') or [{}]
    return ' '.join(str(msgs[-1].get('content') or '').split()[:6])


def server(tape, port, upstream, misses):
    """the HTTP server (not yet serving): with an upstream it records, without one it replays"""
    os.makedirs(tape, exist_ok=True)
    lock = threading.Lock()
    served = collections.Counter()          # how often each request was asked in this run

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, data):
            self.send_response(code); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

        def do_GET(self):                   # run.py asks /api/tags whether a model is there
            if upstream:
                try:
                    self.send(200, urllib.request.urlopen(upstream.rstrip('/') + self.path, timeout=10).read())
                except urllib.error.URLError as e:
                    self.send(502, json.dumps(dict(error=str(e))).encode())
            else:
                self.send(200, b'{"models": []}')

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
            k = key(body); path = os.path.join(tape, k + '.json')
            with lock:
                n = served[k]; served[k] += 1
                rec = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None
            if upstream:
                try:
                    r = urllib.request.urlopen(urllib.request.Request(
                        upstream.rstrip('/') + self.path, body, {'Content-Type': 'application/json'}), timeout=3600)
                    code, data = r.status, r.read()
                except urllib.error.HTTPError as e:
                    code, data = e.code, e.read()
                except urllib.error.URLError as e:
                    return self.send(502, json.dumps(dict(error=str(e))).encode())
                if code == 200:
                    with lock:
                        rec = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else \
                            dict(path=self.path, request=json.loads(body), responses=[])
                        rec['responses'] = rec['responses'][:n] + [json.loads(data)]
                        tmp = path + f'.{threading.get_ident()}.tmp'
                        json.dump(rec, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
                        os.replace(tmp, path)
                return self.send(code, data)
            if rec is None or not rec['responses']:
                with lock:
                    open(misses, 'a', encoding='utf-8').write(json.dumps(dict(key=k, kind=kind(json.loads(body))), ensure_ascii=False) + '\n')
                return self.send(599, json.dumps(dict(error='not on the tape', key=k)).encode())
            self.send(200, json.dumps(rec['responses'][min(n, len(rec['responses']) - 1)], ensure_ascii=False).encode())

    return ThreadingHTTPServer(('127.0.0.1', port), H)


def listing(tape):
    kinds = collections.Counter(); asked = 0
    for f in sorted(os.listdir(tape)):
        if len(f) == 69 and f.endswith('.json'):
            rec = json.load(open(os.path.join(tape, f), encoding='utf-8'))
            kinds[kind(rec['request'])] += 1; asked += len(rec['responses'])
    for k, n in kinds.most_common():
        print(f'{n:6d}  {k}')
    print(f'{sum(kinds.values())} different requests, asked {asked} times')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('record'); p.add_argument('tape'); p.add_argument('--upstream', default='http://127.0.0.1:11434'); p.add_argument('--port', type=int, default=11500)
    p = sub.add_parser('replay'); p.add_argument('tape'); p.add_argument('--port', type=int, default=11500); p.add_argument('--misses')
    p = sub.add_parser('list'); p.add_argument('tape')
    a = ap.parse_args()
    if a.cmd == 'list':
        return listing(a.tape)
    up = a.upstream if a.cmd == 'record' else None
    print(f'{"recording to" if up else "replaying from"} {a.tape} on http://127.0.0.1:{a.port}', flush=True)
    server(a.tape, a.port, up, getattr(a, 'misses', None) or os.path.join(a.tape, 'misses.jsonl')).serve_forever()


if __name__ == '__main__':
    main()
