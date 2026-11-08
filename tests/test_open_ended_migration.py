from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ff14_app.migration_preview import preview_migration
from ff14_core.storage import StateStore, SCHEMA_VERSION


class OpenEndedMigrationTests(unittest.TestCase):
    def test_schema22_preview_and_interrupted_upgrade_preserve_state(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'v22.sqlite3'
            with closing(sqlite3.connect(source)) as connection:
                connection.executescript((Path(__file__).parent / 'fixtures' / 'p3_schema_v16.sql').read_text())
            old = StateStore(source)
            with patch('ff14_core.storage.SCHEMA_VERSION', '22'):
                old.initialize()
            with old._connection() as connection:
                connection.execute('CREATE INDEX event_start_index ON event_candidate(start_at)')
                tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
                          if r[0] not in {'app_meta', 'schema_migration', 'sqlite_sequence'}]
                original = {table: connection.execute(f'SELECT * FROM {table}').fetchall() for table in tables}
            checksum = sha256(source.read_bytes()).hexdigest()
            preview = Path(directory) / 'preview.sqlite3'
            report = preview_migration(source, preview)
            self.assertEqual(report['previous_schema'], '22')
            self.assertEqual(report['preview_schema'], SCHEMA_VERSION)
            self.assertEqual(sha256(source.read_bytes()).hexdigest(), checksum)
            migrated = StateStore(preview)
            migrated.initialize()
            migrated.initialize()
            migrated.validate_integrity()
            with migrated._connection() as connection:
                for table, rows in original.items():
                    actual = connection.execute(f'SELECT * FROM {table}').fetchall()
                    if table == 'event_candidate':
                        actual = [r[:-1] for r in actual]
                    self.assertEqual(actual, rows, table)
                self.assertEqual(next(r[3] for r in connection.execute('PRAGMA table_info(event_candidate)') if r[1] == 'end_at'), 0)
                self.assertTrue(connection.execute("SELECT 1 FROM sqlite_master WHERE name='event_start_index'").fetchone())
            # Interrupt after table replacement but before the schema marker commits.
            migrate = StateStore._ensure_open_end_schema
            def interrupt(connection):
                migrate(connection)
                raise RuntimeError('fixture migration interruption')
            with patch.object(StateStore, '_ensure_open_end_schema', side_effect=interrupt):
                with self.assertRaises(RuntimeError):
                    old.initialize()
            self.assertEqual(old.get_meta('schema_version'), '22')
            with old._connection() as connection:
                self.assertEqual(next(r[3] for r in connection.execute('PRAGMA table_info(event_candidate)') if r[1] == 'end_at'), 1)
            backup = source.with_name(source.name + f'.pre-v22-to-v{SCHEMA_VERSION}.bak')
            backup_hash = sha256(backup.read_bytes()).hexdigest()
            old.initialize()
            old.validate_integrity()
            self.assertEqual(sha256(backup.read_bytes()).hexdigest(), backup_hash)
            self.assertEqual(len(old.list_deliveries()), 2)
