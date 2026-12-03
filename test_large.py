import ctypes
import msvcrt
import tempfile
import unittest
from pathlib import Path
from ctypes import wintypes
import win32process
from scanner import scan


class LargeFileTest(unittest.TestCase):
    def test_five_gib(self):
        size = 5 * 1024**3
        before = win32process.GetProcessMemoryInfo(-1)["PeakWorkingSetSize"]
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            for name in ("large-a", "large-b"):
                with (root / name).open("wb") as stream:
                    # NTFS sparse files have real logical bytes but use little disk space.
                    returned = wintypes.DWORD()
                    ok = ctypes.windll.kernel32.DeviceIoControl(
                        wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno())), 0x900C4,
                        None, 0, None, 0, ctypes.byref(returned), None)
                    if not ok:
                        self.skipTest("Sparse files require a supported local volume")
                    stream.truncate(size)
            groups, errors = scan(root)
            self.assertFalse(errors)
            self.assertEqual([len(v) for v in groups.values()], [2])
            peak = win32process.GetProcessMemoryInfo(-1)["PeakWorkingSetSize"]
            print(f"5 GiB x 2: peak RSS {peak/1048576:.1f} MiB; growth {(peak-before)/1048576:.1f} MiB")
            self.assertLess(peak-before, 128*1048576)

if __name__ == "__main__":
    unittest.main()

