import tempfile
import unittest
import win32file
from pathlib import Path
from scanner import scan

def fixture(root):
    chunk = bytes(range(256)) * 4096
    for name in ("video-a.bin", "renamed.bin"):
        with (root / name).open("wb") as stream:
            for _ in range(50):
                stream.write(chunk)
    for i in (1, 2):
        folder = root / str(i)
        folder.mkdir()
        (folder / "same.bin").write_bytes(bytes([i]) * 2**20)
        # Same ends and size force a full SHA-256 comparison.
        (folder / f"middle-{i}.bin").write_bytes(chunk + bytes([i]) + chunk)
    (root / "unique.bin").write_bytes(chunk * 3)

class EngineTest(unittest.TestCase):
    def test_locked_file_and_ntfs_stream(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            locked = root / "locked.bin"
            auxiliary = root / "extra.bin"
            for path in (locked, auxiliary, root / "clean.bin"):
                path.write_bytes(b"example")
            Path(str(auxiliary) + ":metadata").write_bytes(b"additional data")
            handle = win32file.CreateFile(str(locked), win32file.GENERIC_READ, 0, None,
                                          win32file.OPEN_EXISTING, 0, None)
            try:
                groups, errors = scan(root, 0)
            finally:
                handle.Close()
            self.assertFalse(groups)
            self.assertEqual({p for p, _ in errors}, {str(locked), str(auxiliary)})

    def test_exact(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            fixture(root)
            groups, errors = scan(root)
            self.assertFalse(errors)
            self.assertEqual([{f.path.name for f in g} for g in groups.values()],
                             [{"video-a.bin", "renamed.bin"}])

if __name__ == "__main__":
    unittest.main()

