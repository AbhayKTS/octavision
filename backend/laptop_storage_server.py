"""Laptop-only SQLite/evidence service. Standard library only; trusted private LAN."""
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MAX_BODY = 8 * 1024 * 1024
TTL = 120
NAME = re.compile(r'^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,180}\.(?:jpe?g|png|webp|svg)$', re.I)

class Store:
    def __init__(self, db_path, snapshots):
        self.db_path = Path(db_path)
        if not self.db_path.is_file():
            raise ValueError('Existing laptop database not found; specify its path before starting storage.')
        self.snapshots = Path(snapshots).resolve()
        self.snapshots.mkdir(parents=True, exist_ok=True)
        self.sessions = {}; self.lock = threading.Lock()

    def _authorize_sql(self, action, arg1, arg2, db, trigger):
        if action in {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH}:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_PRAGMA and (arg1 or '').lower() not in {'foreign_keys', 'table_info'}:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or '').lower() in {'load_extension', 'writefile', 'readfile'}:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def open(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10, check_same_thread=False)
        conn.execute('PRAGMA foreign_keys=ON'); conn.set_authorizer(self._authorize_sql)
        ident = secrets.token_urlsafe(32)
        with self.lock:
            # Abandoned sessions are rolled back and removed after a bounded idle time.
            now = time.monotonic()
            for key, value in list(self.sessions.items()):
                if now - value['seen'] > TTL and value['lock'].acquire(blocking=False):
                    try: value['connection'].close(); del self.sessions[key]
                    finally: value['lock'].release()
            self.sessions[ident] = {'connection':conn, 'lock':threading.Lock(), 'seen':now}
        return ident

    def operate(self, ident, operation, args):
        with self.lock:
            session = self.sessions.get(ident)
            if not session: raise KeyError('Storage session expired.')
            session['seen'] = time.monotonic()
        with session['lock']:
            conn = session['connection']
            if operation in {'execute', 'script'}:
                sql = args.get('sql')
                if not isinstance(sql, str) or len(sql) > 100000: raise ValueError('Invalid statement.')
                if operation == 'script': conn.executescript(sql); return {}
                params = args.get('params', [])
                if not isinstance(params, list): raise ValueError('Invalid parameters.')
                cursor = conn.execute(sql, params)
                columns = [d[0] for d in cursor.description] if cursor.description else []
                rows = cursor.fetchall() if columns else []
                return {'columns':columns, 'rows':rows, 'rowcount':cursor.rowcount, 'lastrowid':cursor.lastrowid}
            if operation == 'commit': conn.commit(); return {}
            if operation == 'close':
                try:
                    if args.get('commit'): conn.commit()
                    else: conn.rollback()
                finally:
                    conn.close()
                    with self.lock: self.sessions.pop(ident, None)
                return {}
            raise ValueError('Unknown operation.')

    def file(self, name):
        if not NAME.fullmatch(name) or '..' in name: raise ValueError('Invalid evidence filename.')
        path = (self.snapshots / name).resolve()
        if path.parent != self.snapshots: raise ValueError('Invalid evidence filename.')
        return path


def create_server(store, token, host='127.0.0.1', port=0):
    if len(token) < 24: raise ValueError('Storage token must contain at least 24 characters.')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass  # No tokens, queries, paths or evidence in logs.
        def send(self, code, body=b'', content_type='application/json'):
            self.send_response(code); self.send_header('Content-Type', content_type); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control','no-store'); self.end_headers()
            if self.command != 'HEAD': self.wfile.write(body)
        def send_json(self, code, value): self.send(code, json.dumps(value).encode('utf-8'))
        def body(self):
            try: size = int(self.headers.get('Content-Length', '0'))
            except ValueError: raise ValueError('Invalid content length.')
            if not 0 <= size <= MAX_BODY: raise ValueError('Request too large.')
            return self.rfile.read(size)
        def dispatch(self):
            if not hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+token):
                self.send_json(401, {'error':'Unauthorized.'}); return
            path = urlsplit(self.path).path
            if path == '/v1/health' and self.command == 'GET':
                self.send_json(200, {'ok':True}); return
            if path.startswith('/v1/snapshots/'):
                target = store.file(path[len('/v1/snapshots/'):])
                if self.command == 'HEAD': self.send(200 if target.is_file() else 404); return
                if self.command == 'GET':
                    if not target.is_file(): self.send_json(404, {'error':'Evidence unavailable.'}); return
                    self.send(200, target.read_bytes(), mimetypes.guess_type(target.name)[0] or 'application/octet-stream'); return
                if self.command == 'POST':
                    content = self.body()
                    if not content: raise ValueError('Empty evidence.')
                    with target.open('xb') as f: f.write(content)
                    self.send_json(201, {'ok':True}); return
            if self.command == 'POST' and path == '/v1/tx/start':
                self.send_json(201, {'id':store.open()}); return
            parts = path.strip('/').split('/')
            if self.command == 'POST' and len(parts)==4 and parts[:2]==['v1','tx']:
                data=json.loads(self.body() or b'{}')
                result=store.operate(parts[2],parts[3],data)
                self.send_json(200,result); return
            self.send_json(404,{'error':'Not found.'})
        def handle_request(self):
            try: self.dispatch()
            except FileExistsError: self.send_json(409,{'error':'Evidence already exists.'})
            except (ValueError, KeyError, json.JSONDecodeError): self.send_json(400,{'error':'Invalid storage request.'})
            except sqlite3.IntegrityError: self.send_json(409,{'error':'Database constraint violation.','kind':'integrity'})
            except sqlite3.Error: self.send_json(409,{'error':'Database operation failed.','kind':'sqlite'})
            except OSError: self.send_json(503,{'error':'Laptop storage is unavailable.'})
        do_GET=handle_request; do_POST=handle_request; do_HEAD=handle_request
    return ThreadingHTTPServer((host,port),Handler)

if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    store = Store(os.environ.get('OCTAVISION_LAPTOP_DB', str(root/'data'/'octavision.db')),
                  os.environ.get('OCTAVISION_LAPTOP_SNAPSHOTS', str(root/'data'/'snapshots')))
    token = os.environ.get('OCTAVISION_STORAGE_TOKEN','')
    server = create_server(store, token, os.environ.get('OCTAVISION_STORAGE_HOST','127.0.0.1'),
                           int(os.environ.get('OCTAVISION_STORAGE_PORT','5020')))
    print('Laptop storage service running; database and evidence stay on this laptop.', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
