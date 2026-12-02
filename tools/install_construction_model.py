"""Install and explicitly activate the BuildVision v0.3 construction checkpoint."""
import argparse
import hashlib
import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REVISION = '79673cff5a8bb249fc8ec9cca3daa19e2ef95191'
URL = f'https://huggingface.co/constructelligence/construction-site-safety-hazards/resolve/{REVISION}/buildvision-hazards-v0.3.pt'
SHA256 = 'ab31a6b2ddcd21a081d6393a11e8062a058c218c333be11481fc0678a9c67e2e'
TARGET = ROOT / 'weights' / 'buildvision-hazards-v0.3.pt'
DB_PATH = ROOT / 'backend' / 'data' / 'octavision.db'


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def install():
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    if TARGET.exists():
        if file_hash(TARGET) != SHA256:
            raise ValueError(f'{TARGET} exists but has an unexpected checksum; not overwriting it')
        print('Verified existing checkpoint:', TARGET)
        return
    with tempfile.TemporaryDirectory(dir=TARGET.parent) as tmp:
        download = Path(tmp) / 'model.pt'
        digest, size = hashlib.sha256(), 0
        with urlopen(URL, timeout=90) as response, download.open('wb') as output:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > 50 * 1024 * 1024:
                    raise ValueError('Download exceeded the maximum expected size')
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != SHA256:
            raise ValueError('Checkpoint checksum mismatch; installation aborted')
        # Exclusive creation avoids overwriting any user model.
        with TARGET.open('xb') as output, download.open('rb') as source:
            while chunk := source.read(1024 * 1024):
                output.write(chunk)
    print('Installed verified checkpoint:', TARGET)


def activate():
    if not DB_PATH.is_file():
        raise FileNotFoundError('Database not found. Start the backend once, stop it, then retry with --activate.')
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute("SELECT * FROM model_registry WHERE site_type='construction' ORDER BY id").fetchall()
        if not rows:
            raise ValueError('Construction model registry entry is missing; no changes were made.')
        current = rows[0]
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = TARGET.parent / f'construction-registry-backup-{stamp}.json'
        with backup.open('x', encoding='utf-8') as out:
            json.dump(dict(current), out, indent=2)
        db.execute('UPDATE model_registry SET name=?, version=?, status=?, weights_path=? WHERE id=?',
                   ('BuildVision construction PPE', 'v0.3', 'Configured', str(TARGET.resolve()), current['id']))
        db.commit()
    print('Construction profile activated. Previous registry entry saved to:', backup)
    print('Restart the backend and check Model status. Validate against your footage before use.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activate', action='store_true', help='Update construction model registry after download')
    args = parser.parse_args()
    try:
        install()
        if args.activate:
            activate()
        else:
            print('Downloaded only. Run again with --activate to select it for construction.')
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'Installation failed: {exc}\n')
