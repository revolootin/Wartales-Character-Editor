"""Development only: serves the interface in a normal browser at http://localhost:8765/?dev
and answers the same API calls as the pywebview window (POST /api/<method> with a JSON list of arguments).
Edits work on a COPY of the save when --copy is given (default: the scratch copy in dev_copy/)."""
import json
import os
import shutil
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'core'))
import api  # noqa: E402

A = api.Api()
COPY_DIR = os.path.join(HERE, 'dev_copy')
_orig_list = A.list_saves


def list_copies():
    """The dev server only offers copies of the saves, never the real files."""
    os.makedirs(COPY_DIR, exist_ok=True)
    out = []
    for s in _orig_list()['saves']:
        dst = os.path.join(COPY_DIR, 'beta' if s['beta'] else '', s['name'])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not os.path.exists(dst):
            shutil.copy2(s['path'], dst)
        out.append(dict(s, path=dst, name=s['name'] + ' (dev copy)'))
    return {'ok': True, 'saves': out, 'folder': COPY_DIR}


A.list_saves = list_copies
A._clean_backups = lambda folder: 0   # never the real backups of the game folder
api.game_running = lambda: False


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(HERE, 'ui'), **k)

    def log_message(self, *a):
        pass

    def do_POST(self):
        name = self.path.split('/api/', 1)[-1]
        # only the page this server gave out: any other site open in the browser could post here too
        mine = ['%s:%d' % (h, self.server.server_port) for h in ('localhost', '127.0.0.1')]
        if self.headers.get('Host') not in mine or name.startswith('_') or \
                self.headers.get('Origin') not in [None] + ['http://' + h for h in mine]:
            self.send_error(403)
            return
        args = json.loads(self.rfile.read(int(self.headers['Content-Length'])) or b'[]')
        try:
            r = getattr(A, name)(*args)
        except Exception as ex:
            r = {'ok': False, 'error': repr(ex)}
        data = json.dumps(r).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    print('http://localhost:8765/?dev')
    ThreadingHTTPServer(('127.0.0.1', 8765), H).serve_forever()
