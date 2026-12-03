import csv
import tempfile
import unittest
from pathlib import Path
from win32com.client import Dispatch
from cleanup import execute
from scanner import scan
from test_scanner import fixture


class RecycleTest(unittest.TestCase):
    def test_recycle(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            fixture(root)
            groups, _ = scan(root)
            a, b = next(iter(groups.values()))
            log = root / "plan.csv"
            with self.assertRaises(ValueError):
                execute(groups, {a, b}, log)
            self.assertFalse(log.exists())
            log.touch()
            with self.assertRaises(FileExistsError):
                execute(groups, {a}, log)
            self.assertTrue(a.path.exists())
            moved, errors = execute(groups, {a}, root / "review.csv")
            self.assertFalse(errors, errors)
            self.assertEqual(moved, [a])
            self.assertFalse(a.path.exists())
            self.assertTrue(b.path.is_file())
            with (root / "review.csv").open(encoding="utf-8-sig") as stream:
                row = list(csv.reader(stream))[1]
            self.assertEqual(row[0], str(a.path))
            self.assertEqual(row[-1], str(b.path))
            items = Dispatch("Shell.Application").NameSpace(10).Items()
            matches = [i for i in items if i.ExtendedProperty("System.Recycle.DeletedFrom") == str(root)
                       and Path(i.Path).stat().st_size == a.size]
            self.assertEqual(len(matches), 1)

    def test_changed_keeper(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            fixture(root)
            groups, _ = scan(root)
            a, b = next(iter(groups.values()))
            b.path.write_bytes(b"changed")
            moved, errors = execute(groups, {a}, root / "plan.csv")
            self.assertFalse(moved)
            self.assertEqual(len(errors), 1)
            self.assertTrue(a.path.exists())

if __name__ == "__main__":
    unittest.main()
