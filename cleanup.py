import csv
import ctypes
import hashlib
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pythoncom
from win32com.server.exception import COMException
from win32com.shell import shell, shellcon
from send2trash.win import modern
from send2trash.win.IFileOperationProgressSink import FileOperationProgressSink

from scanner import BLOCK, check_streams, open_read, safe_path


def plan(groups, selected):
    actions = []
    for (_, expected), members in groups.items():
        targets = [f for f in members if f in selected]
        if not targets:
            continue
        keepers = [f for f in members if f not in selected]
        if not keepers:
            raise ValueError("Mỗi nhóm phải giữ lại ít nhất một bản.")
        actions.extend((target, keepers[0], expected) for target in targets)
    if len(actions) != len(selected) or not actions:
        raise ValueError("Danh sách chọn không hợp lệ.")
    return actions


def write_manifest(path, actions):
    with Path(path).open("x", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["Tệp chuyển vào Thùng rác", "Byte", "Ngày sửa", "SHA-256", "Bản giữ lại"])
        for target, keeper, expected in actions:
            writer.writerow([str(target.path), target.size,
                             datetime.fromtimestamp(target.modified/1e9).isoformat(),
                             expected.hex(), str(keeper.path)])
        out.flush()
        os.fsync(out.fileno())


class RecycleGuard(FileOperationProgressSink):
    def __init__(self, target):
        super().__init__()
        self.target = target
        self.recycled = False

    def PreDeleteItem(self, flags, item):
        try:
            if not flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE:
                raise OSError("Windows không cho phép dùng Thùng rác.")
            path = Path(item.GetDisplayName(shellcon.SIGDN_FILESYSPATH))
            safe_path(path)
            check_streams(path)
            if path != self.target.path or self.target != self.target.snapshot(path, path.stat()):
                raise OSError("Đường dẫn đã thay đổi.")
        except Exception as exc:
            raise COMException(desc=str(exc), scode=-2147467260) from exc

    def PostDeleteItem(self, flags, item, hr_delete, newly_created):
        self.recycled = hr_delete >= 0 and newly_created is not None


def recycle_one(target, keeper, expected):
    for f in (target, keeper):
        safe_path(f.path)
    if ctypes.windll.kernel32.GetDriveTypeW(target.path.anchor) != 3:
        raise OSError("Chỉ hỗ trợ Thùng rác trên ổ cục bộ cố định.")
    with open_read(keeper.path) as kept, open_read(target.path, allow_move=True) as chosen:
        keeper.verify(kept)
        target.verify(chosen)
        check_streams(target.path)
        check_streams(keeper.path)
        hasher = hashlib.sha256()
        while True:
            block = kept.read(BLOCK)
            if block != chosen.read(BLOCK):
                raise OSError("Nội dung hai bản đã khác nhau.")
            if not block:
                break
            hasher.update(block)
        if hasher.digest() != expected:
            raise OSError("Nội dung khác kết quả quét.")
        guard = RecycleGuard(target)
        # Use Send2Trash's modern backend with an explicit veto on permanent deletion.
        def sink():
            return pythoncom.WrapObject(guard, shell.IID_IFileOperationProgressSink)
        with patch.object(modern, "create_sink", sink):
            modern.send2trash(str(target.path))
        if not guard.recycled or target.path.exists():
            raise OSError("Windows chưa xác nhận chuyển tệp vào Thùng rác.")


def execute(groups, selected, manifest):
    actions = plan(groups, selected)
    write_manifest(manifest, actions)
    moved = []
    errors = []
    for target, keeper, expected in actions:
        try:
            recycle_one(target, keeper, expected)
            moved.append(target)
        except Exception as exc:
            errors.append((str(target.path), str(exc)))
    return moved, errors
