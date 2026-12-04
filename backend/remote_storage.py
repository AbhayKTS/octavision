"""Pi-side remote laptop storage adapter. Never falls back to local storage."""
import ipaddress
import os
import re
import sqlite3
from urllib.parse import urlsplit
import requests

class StorageUnavailable(RuntimeError): pass
class SnapshotMissing(Exception): pass


def enabled():
    return os.environ.get('OCTAVISION_STORAGE_MODE', '').lower() == 'remote'


def config():
    url = os.environ.get('OCTAVISION_STORAGE_URL', '').rstrip('/')
    token = os.environ.get('OCTAVISION_STORAGE_TOKEN', '')
    try:
        parsed = urlsplit(url)
        address = ipaddress.ip_address(parsed.hostname)
        networks = ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','fc00::/7')
        private = address.is_loopback or address.is_link_local or any(address in n for n in map(ipaddress.ip_network, networks) if n.version == address.version)
        _ = parsed.port
    except (TypeError,ValueError):
        raise StorageUnavailable('Laptop storage requires a private numeric IP address and port.')
    if parsed.scheme != 'http' or not private or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or len(token) < 24:
        raise StorageUnavailable('Laptop storage URL or token is not configured correctly.')
    return url,token


def request(method, path, *, data=None, json=None, allow_missing=False):
    url, token = config()
    session = requests.Session(); session.trust_env = False
    try:
        response = session.request(method, url+path, data=data, json=json, headers={'Authorization':'Bearer '+token}, timeout=(3,15), allow_redirects=False)
        if allow_missing and response.status_code == 404: raise SnapshotMissing()
        if response.status_code == 401: raise StorageUnavailable('Laptop storage authentication failed.')
        if response.status_code == 409:
            try: kind = response.json().get('kind')
            except ValueError: kind = None
            if kind == 'integrity': raise sqlite3.IntegrityError('Laptop database constraint violation.')
            raise sqlite3.OperationalError('Laptop database operation failed.')
        if response.status_code >= 400:
            raise StorageUnavailable('Laptop storage is unavailable or rejected the request.')
        if 300 <= response.status_code < 400: raise StorageUnavailable('Laptop storage redirects are not allowed.')
        return response
    except requests.RequestException as exc:
        raise StorageUnavailable('Laptop storage is offline or unreachable. Events cannot be saved.') from exc
    finally: session.close()


class Row:
    def __init__(self, columns, values): self.columns=columns; self.values=values
    def keys(self): return self.columns
    def __getitem__(self, key): return self.values[key] if isinstance(key,int) else self.values[self.columns.index(key)]
    def __iter__(self): return iter(self.values)

class Cursor:
    def __init__(self, data):
        self.rows=[Row(data['columns'], row) for row in data['rows']]; self.position=0
        self.rowcount=data['rowcount']; self.lastrowid=data['lastrowid']
    def fetchone(self):
        if self.position >= len(self.rows): return None
        row=self.rows[self.position]; self.position += 1; return row
    def fetchall(self):
        rows=self.rows[self.position:]; self.position=len(self.rows); return rows
    def __iter__(self): return iter(self.fetchall())

class Connection:
    def __init__(self): self.ident=request('POST','/v1/tx/start').json()['id']; self.closed=False
    def _op(self, action, body=None): return request('POST',f'/v1/tx/{self.ident}/{action}',json=body or {}).json()
    def execute(self, sql, params=()): return Cursor(self._op('execute',{'sql':sql,'params':list(params)}))
    def executescript(self, sql): self._op('script',{'sql':sql}); return self
    def commit(self): self._op('commit')
    def __enter__(self): return self
    def __exit__(self, kind, value, tb):
        if not self.closed:
            self.closed=True
            try: self._op('close',{'commit':kind is None})
            except Exception:
                if kind is None: raise
        return False


def snapshot_name(name):
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,180}\.(?:jpe?g|png|webp|svg)', name, re.I) or '..' in name:
        raise SnapshotMissing()
    return name

def put_snapshot(name, content): request('POST','/v1/snapshots/'+snapshot_name(name),data=content)
def get_snapshot(name): return request('GET','/v1/snapshots/'+snapshot_name(name),allow_missing=True)
def snapshot_exists(name):
    try: return request('HEAD','/v1/snapshots/'+snapshot_name(name),allow_missing=True).status_code == 200
    except SnapshotMissing: return False
