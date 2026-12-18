"""Older data is brought forward safely, newer data is refused, and a copy is kept first."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from coach import db as dbmod
from coach.db import DB, DatabaseTooNew


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "coach.db"
        self.addCleanup(self._clean)

    def _clean(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def version(self):
        con = sqlite3.connect(self.path)
        try:
            return con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()

    def test_new_database_gets_the_current_version(self):
        db = DB(self.path)
        db.close()
        self.assertEqual(self.version(), dbmod.SCHEMA_VERSION)

    def test_existing_database_without_a_version_counts_as_version_one(self):
        db = DB(self.path)
        db.close()
        con = sqlite3.connect(self.path)
        con.execute("PRAGMA user_version = 0")
        con.close()
        DB(self.path).close()  # opens without any migration and without a copy
        self.assertEqual(self.version(), dbmod.SCHEMA_VERSION)
        self.assertFalse((self.dir / "backups").exists())

    def test_migration_runs_once_after_a_copy(self):
        db = DB(self.path)
        db.execute("INSERT INTO settings(key,value) VALUES('theme','\"light\"')")
        db.close()
        steps = {2: ("ALTER TABLE games ADD COLUMN note TEXT",)}
        with mock.patch.object(dbmod, "SCHEMA_VERSION", 2), mock.patch.object(dbmod, "MIGRATIONS", steps):
            db = DB(self.path)
            self.assertIn("note", [r["name"] for r in db.query("PRAGMA table_info(games)")])
            self.assertEqual(db.get("theme"), "light")  # what was there is still there
            db.close()
            self.assertEqual(self.version(), 2)
            copy = self.dir / "backups" / "coach-before-schema-2.db"
            self.assertTrue(copy.is_file())
            self.assertNotIn("note", [r[1] for r in sqlite3.connect(copy).execute("PRAGMA table_info(games)")])
            DB(self.path).close()  # a second start changes nothing
            self.assertEqual(len(list((self.dir / "backups").glob("*.db"))), 1)

    def test_a_failing_migration_leaves_the_data_as_it_was(self):
        DB(self.path).close()
        steps = {2: ("ALTER TABLE games ADD COLUMN note TEXT", "ALTER TABLE nonsense ADD COLUMN x TEXT")}
        with mock.patch.object(dbmod, "SCHEMA_VERSION", 2), mock.patch.object(dbmod, "MIGRATIONS", steps):
            with self.assertRaises(sqlite3.Error):
                DB(self.path)
        self.assertEqual(self.version(), 1)
        con = sqlite3.connect(self.path)
        self.assertNotIn("note", [r[1] for r in con.execute("PRAGMA table_info(games)")])
        con.close()

    def test_newer_data_is_refused(self):
        DB(self.path).close()
        con = sqlite3.connect(self.path)
        con.execute(f"PRAGMA user_version = {dbmod.SCHEMA_VERSION + 1}")
        con.close()
        with self.assertRaises(DatabaseTooNew):
            DB(self.path)

    def test_only_the_newest_copies_are_kept(self):
        import os, time
        db = DB(self.path)
        base = time.time() - 1000
        for i in range(dbmod.KEEP_SNAPSHOTS + 2):
            self.assertIsNotNone(db.snapshot(f"n{i}"))
            os.utime(self.dir / "backups" / f"coach-n{i}.db", (base + i, base + i))
        names = sorted(p.name for p in (self.dir / "backups").glob("*.db"))
        self.assertEqual(len(names), dbmod.KEEP_SNAPSHOTS)
        self.assertIn(f"coach-n{dbmod.KEEP_SNAPSHOTS + 1}.db", names)  # the newest stays
        self.assertNotIn("coach-n0.db", names)
        db.close()

    def test_keep_first_leaves_the_original_copy(self):
        db = DB(self.path)
        db.set("theme", "light")
        first = db.snapshot("g", keep_first=True)
        db.set("theme", "dark")
        self.assertEqual(db.snapshot("g", keep_first=True), first)
        db.close()
        self.assertEqual(DB(first).get("theme"), "light")  # not the later, changed state

    def test_copy_is_a_working_database(self):
        db = DB(self.path)
        db.set("theme", "light")
        copy = db.snapshot("check")
        db.close()
        self.assertEqual(DB(copy).get("theme"), "light")


if __name__ == "__main__":
    unittest.main()
