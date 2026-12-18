"""A Stockfish that cannot run here is reported in plain words, and another build is used instead."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from coach import engine
from coach.engine import EngineMissing, EngineUnsupported, find_stockfish, probe

PY = Path(sys.executable)


def program(folder: Path, name: str, body: str) -> Path:
    """A stand-in 'engine': a .cmd file that runs a Python snippet."""
    path = folder / name
    path.write_text(f'@"{PY}" -c "{body}"\r\n', encoding="ascii")
    return path


@unittest.skipUnless(sys.platform == "win32", "uses .cmd files")
class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        engine._PROBED.clear()

    def test_working_engine(self):
        ok = program(self.dir, "stockfish.cmd", "print('uciok')")
        self.assertIsNone(probe(ok))

    def test_engine_that_dies_at_once(self):
        bad = program(self.dir, "stockfish.cmd", "import sys; sys.exit(0x1D)")
        reason = probe(bad)
        self.assertIn("cannot run it", reason)
        self.assertIn("0x1d", reason)

    def test_missing_file(self):
        self.assertIn("cannot be read", probe(self.dir / "nothing.exe"))

    def test_answer_is_remembered(self):
        ok = program(self.dir, "stockfish.cmd", "print('uciok')")
        probe(ok)
        with mock.patch.object(engine.subprocess, "run", side_effect=AssertionError("asked twice")):
            self.assertIsNone(probe(ok))

    def test_falls_back_to_a_second_build(self):
        program(self.dir, "stockfish.exe", "import sys; sys.exit(1)")
        program(self.dir, "stockfish-sse41.exe", "print('uciok')")
        with mock.patch.object(engine, "ENGINE_FOLDERS", [self.dir]), mock.patch.object(engine.shutil, "which", return_value=None):
            with mock.patch.object(engine, "probe", side_effect=lambda p: None if "sse41" in str(p) else "no"):
                self.assertTrue(find_stockfish().endswith("stockfish-sse41.exe"))

    def test_nothing_runs(self):
        program(self.dir, "stockfish.exe", "import sys; sys.exit(1)")
        with mock.patch.object(engine, "ENGINE_FOLDERS", [self.dir]), mock.patch.object(engine.shutil, "which", return_value=None):
            with mock.patch.object(engine, "probe", return_value="cannot run here"):
                with self.assertRaises(EngineUnsupported) as caught:
                    find_stockfish()
        self.assertIn("cannot run here", str(caught.exception))
        self.assertIsInstance(caught.exception, EngineMissing)  # old handlers keep working

    def test_main_build_comes_before_others(self):
        program(self.dir, "stockfish-sse41.exe", "print('uciok')")
        program(self.dir, "stockfish.exe", "print('uciok')")
        with mock.patch.object(engine, "ENGINE_FOLDERS", [self.dir]), mock.patch.object(engine.shutil, "which", return_value=None):
            with mock.patch.object(engine, "probe", return_value=None):
                self.assertTrue(find_stockfish().endswith("stockfish.exe"))


if __name__ == "__main__":
    unittest.main()
