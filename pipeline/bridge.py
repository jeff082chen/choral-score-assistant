#!/usr/bin/env python3
"""A stand-in for the local model: whoever runs the session answers its questions.

The pipeline puts four kinds of questions to a local model through Ollama's HTTP interface (which of two readings of
a bar is on the page, what the lyrics say, what the user's answer means, which reading a character has). Where no
local model can run (a cloud session), this server takes its place: every question is written to a folder and the
pipeline waits until the answer is written beside it. The one who answers is the assistant running the session.

  bridge.py serve DIR [--port 11434]     the server; point the pipeline at it with --host http://127.0.0.1:PORT
  bridge.py pending DIR                  the questions waiting: id, prompt file, images, the answer's schema
  bridge.py answer DIR ID ANSWER.json    hand in an answer (checked against the schema's required keys)

A question asked before is answered from the folder without asking again, so a run can be repeated.
DIR/ID/: prompt.txt, schema.json, image-N.png, and answer.json once answered."""
import argparse, base64, hashlib, json, os, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def missing(answer, schema):
    """keys the schema requires that the answer lacks (top level and one level down)"""
    out = [k for k in schema.get('required') or [] if k not in answer] if isinstance(answer, dict) else ['an object']
    for k, sub in (schema.get('properties') or {}).items():
        if isinstance(answer, dict) and isinstance(answer.get(k), dict):
            out += [f'{k}.{x}' for x in missing(answer[k], sub)]
    return out


def serve(folder, port):
    os.makedirs(folder, exist_ok=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, obj):
            out = json.dumps(obj).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(out)

        def do_GET(self):               # run.py looks at /api/tags to see whether a model is there
            self.reply(dict(models=[dict(name='session')]))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            msg = body['messages'][-1]
            images = msg.get('images') or []
            qid = hashlib.sha256(json.dumps([msg['content'], body.get('format'), images], sort_keys=True).encode()).hexdigest()[:12]
            d = os.path.join(folder, qid)
            if not os.path.exists(os.path.join(d, 'schema.json')):
                os.makedirs(d, exist_ok=True)
                open(os.path.join(d, 'prompt.txt'), 'w').write(msg['content'])
                for i, b64 in enumerate(images, 1):
                    open(os.path.join(d, f'image-{i}.png'), 'wb').write(base64.b64decode(b64))
                json.dump(dict(asked=time.time()), open(os.path.join(d, 'asked.json'), 'w'))
                json.dump(body.get('format') or {}, open(os.path.join(d, 'schema.json'), 'w'), ensure_ascii=False, indent=1)
            ans = os.path.join(d, 'answer.json')
            while not os.path.exists(ans):
                time.sleep(1)
            self.reply(dict(message=dict(content=open(ans).read(), thinking=''), eval_count=0, prompt_eval_count=0, load_duration=0))

    print(f'questions are written to {folder}; pipeline: --host http://127.0.0.1:{port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


def pending(folder):
    out = []
    for qid in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        d = os.path.join(folder, qid)
        if os.path.exists(os.path.join(d, 'schema.json')) and not os.path.exists(os.path.join(d, 'answer.json')):
            out.append(dict(id=qid, prompt=os.path.join(d, 'prompt.txt'), schema=os.path.join(d, 'schema.json'),
                            images=sorted(os.path.join(d, f) for f in os.listdir(d) if f.startswith('image-'))))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('serve'); p.add_argument('dir'); p.add_argument('--port', type=int, default=11434)
    p = sub.add_parser('pending'); p.add_argument('dir')
    p = sub.add_parser('answer'); p.add_argument('dir'); p.add_argument('id'); p.add_argument('file')
    a = ap.parse_args()
    if a.cmd == 'serve':
        serve(a.dir, a.port)
    elif a.cmd == 'pending':
        print(json.dumps(pending(a.dir), ensure_ascii=False, indent=1))
    else:
        d = os.path.join(a.dir, a.id)
        answer = json.load(open(a.file))
        lack = missing(answer, json.load(open(os.path.join(d, 'schema.json'))))
        if lack:
            sys.exit(f'the answer lacks: {", ".join(lack)}')
        tmp = os.path.join(d, 'answer.json.tmp')
        json.dump(answer, open(tmp, 'w'), ensure_ascii=False)
        os.replace(tmp, os.path.join(d, 'answer.json'))
        print(f'answered {a.id}; {len(pending(a.dir))} waiting')


if __name__ == '__main__':
    main()
