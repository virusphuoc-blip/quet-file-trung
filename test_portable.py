import argparse
import subprocess
import tempfile
import time
import csv
import shutil
from pathlib import Path
from test_scanner import fixture


def smoke(executable):
    from pywinauto import Desktop
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
        root = Path(directory)
        fixture(root)
        proc = subprocess.Popen([str(executable.resolve())])
        try:
            desktop = Desktop(backend="uia")
            window = desktop.window(title="VHP Duplicate File Scanner", control_type="Window")
            window.wait("visible", timeout=60)
            edits = window.descendants(control_type="Edit")
            edits[0].set_edit_text(directory)
            window.child_window(title="Quét tệp trùng", control_type="Button").invoke()
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                labels = {w.window_text() for w in window.descendants()}
                if "Hoàn tất • 1 nhóm trùng" in labels:
                    assert any("7 tệp" in s and "1 bản trùng" in s for s in labels), labels
                    assert {str(root / n) for n in ("renamed.bin", "video-a.bin")} <= labels, labels
                    print("Portable GUI: seven files, one group, both expected paths displayed.")
                    break
                time.sleep(.2)
            else:
                raise AssertionError(str(labels))
            cell = window.descendants(control_type="DataItem")[0]
            cell.click_input(coords=(9, cell.rectangle().height() // 2))
            window.child_window(title="Xem lại và chuyển vào Thùng rác…", control_type="Button").invoke()
            confirm = window.child_window(title="Xác nhận và lưu CSV…", control_type="Button")
            confirm.wait("visible", timeout=10)
            confirm.invoke()
            save = window.child_window(title="Lưu danh sách vào tệp CSV mới", control_type="Window")
            save.wait("visible", timeout=10)
            save.child_window(auto_id="1", control_type="Button").invoke()
            window.child_window(title_re="Đã chuyển 1/1 tệp.*", control_type="Text").wait("visible", timeout=20)
            label = window.child_window(title_re="Danh sách đã xuất: .*", control_type="Text")
            path = Path(label.window_text().removeprefix("Danh sách đã xuất: "))
            with path.open(encoding="utf-8-sig") as stream:
                row = list(csv.reader(stream))[1]
            target, keeper = Path(row[0]), Path(row[-1])
            assert target.parent == keeper.parent == root and not target.exists() and keeper.exists()
            shutil.move(path, root / "manifest.csv")
            from win32com.client import Dispatch
            assert any(i.ExtendedProperty("System.Recycle.DeletedFrom") == str(root)
                       for i in Dispatch("Shell.Application").NameSpace(10).Items())
            print("Portable GUI: CSV saved, selected file recycled, keeper verified.")
        finally:
            if proc.poll() is None:
                if window.exists(timeout=1):
                    window.close()
                proc.wait(timeout=20)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    smoke(parser.parse_args().executable)
