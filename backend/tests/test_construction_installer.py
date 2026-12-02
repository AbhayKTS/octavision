import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

module_path = Path(__file__).resolve().parents[2] / 'tools' / 'install_construction_model.py'
spec = importlib.util.spec_from_file_location('construction_installer', module_path)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class ConstructionInstallerTests(unittest.TestCase):
    def test_activation_preserves_other_profiles_and_backups_old_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'weights' / 'model.pt'
            target.parent.mkdir()
            target.write_bytes(b'model')
            db_path = root / 'app.db'
            with sqlite3.connect(db_path) as db:
                db.execute('CREATE TABLE model_registry(id INTEGER PRIMARY KEY, name TEXT, site_type TEXT, version TEXT, status TEXT, weights_path TEXT)')
                db.executemany('INSERT INTO model_registry VALUES(?,?,?,?,?,?)', [(1,'Old','construction','old','Connected','old.pt'), (2,'Road','road','v1','Connected','road.pt')])
            with patch.object(installer, 'TARGET', target), patch.object(installer, 'DB_PATH', db_path):
                installer.activate()
            with sqlite3.connect(db_path) as db:
                rows = db.execute('SELECT site_type,weights_path FROM model_registry ORDER BY id').fetchall()
            self.assertEqual(rows, [('construction', str(target.resolve())), ('road', 'road.pt')])
            backup = list(target.parent.glob('construction-registry-backup-*.json'))
            self.assertEqual(len(backup), 1)
            self.assertEqual(json.loads(backup[0].read_text())['weights_path'], 'old.pt')

    def test_wrong_existing_checksum_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'model.pt'
            target.write_bytes(b'other')
            with patch.object(installer, 'TARGET', target), self.assertRaises(ValueError):
                installer.install()
            self.assertEqual(target.read_bytes(), b'other')
