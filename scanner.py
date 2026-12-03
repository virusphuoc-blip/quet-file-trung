import ctypes
import hashlib
import msvcrt
import os
import stat
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
import win32file

BLOCK = 1024 * 1024
FILTERS = {
    "Tất cả": set(),
    "Ảnh": set(".jpg .jpeg .png .bmp .gif .webp .tif .tiff .heic .avif".split()),
    "Video": set(".mp4 .mov .mkv .avi .wmv .m4v .webm .mpeg".split()),
    "Tài liệu": set(".pdf .doc .docx .xls .xlsx .ppt .pptx .txt .csv .odt .ods .rtf".split()),
    "Âm thanh": set(".mp3 .wav .flac .aac .m4a .ogg .wma".split()),
}
create_file = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
create_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
create_file.restype = wintypes.HANDLE


def open_read(path, allow_move=False):
    # Deny writers while comparing content. Keepers also deny rename/delete.
    handle = create_file(str(path), 0x80000000, 1 | (4 if allow_move else 0),
                         None, 3, 0x08000000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")


def check_streams(path):
    if any(name != "::$DATA" for _, name in win32file.FindStreams(str(path))):
        raise OSError("Tệp có luồng dữ liệu phụ NTFS")


def safe_path(path):
    for item in (path, *path.parents):
        if item.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("Liên kết hoặc điểm chuyển hướng")
        

@dataclass(frozen=True)
class File:
    path: Path
    size: int
    modified: int
    device: int
    inode: int

    @classmethod
    def snapshot(cls, path, info):
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError("Không phải tệp thường độc lập")
        return cls(path, info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)

    def verify(self, stream):
        if self != self.snapshot(self.path, os.fstat(stream.fileno())):
            raise OSError("Tệp đã thay đổi kể từ khi quét")


class Control:
    def __init__(self):
        self.ready = threading.Event()
        self.ready.set()
        self.cancelled = False

    def checkpoint(self):
        self.ready.wait()
        if self.cancelled:
            raise InterruptedError("Đã dừng")

    def stop(self):
        self.cancelled = True
        self.ready.set()


def digest(stream, partial=False, control=None, advance=None):
    hasher = hashlib.sha256()
    if partial:
        hasher.update(stream.read(4096))
        stream.seek(max(0, stream.seek(0, 2) - 4096))
        hasher.update(stream.read(4096))
    else:
        while True:
            if control:
                control.checkpoint()
            block = stream.read(BLOCK)
            if not block:
                break
            hasher.update(block)
            if advance:
                advance(len(block))
    return hasher.digest()


def scan(root, minimum=1048576, extensions=None, excluded=(), control=None, report=lambda *args: None):
    root = Path(os.path.abspath(root))
    system = Path(os.environ["SystemRoot"])
    blocked = {system, system.parent / "Program Files", system.parent / "Program Files (x86)",
               *(Path(os.environ[key]) for key in ("ProgramFiles", "ProgramFiles(x86)", "AppData",
                 "LocalAppData") if key in os.environ),
               *(Path(os.path.abspath(p.strip())) for p in map(str, excluded) if p.strip())}
    def excluded_path(p):
        return any(s.casefold() in {"appdata", "$recycle.bin", "system volume information"}
                   for s in p.parts) or any(p == b or b in p.parents for b in blocked)

    safe_path(root)
    if excluded_path(root):
        raise ValueError("Thư mục đã chọn thuộc danh sách loại trừ.")
    control = control or Control()
    sizes = defaultdict(list)
    errors = []
    stack = [root]
    count = volume = duplicates = 0
    lock = threading.Lock()
    last = 0
    done = total = 0
    phase_start = time.monotonic()
    phase = "Duyệt thư mục"
    current = root

    def emit(force=False):
        nonlocal last
        now = time.monotonic()
        if force or now - last > 0.15:
            last = now
            eta = (now-phase_start)*(total-done)/done if done else None
            report(phase, str(current), count, volume, duplicates, eta)

    def advance(n):
        nonlocal done
        with lock:
            done += n
            emit()

    while stack:
        current = stack.pop()
        control.checkpoint()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    control.checkpoint()
                    path = Path(entry.path)
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            if not excluded_path(path):
                                stack.append(path)
                        elif stat.S_ISREG(info.st_mode):
                            count += 1
                            volume += info.st_size
                            if info.st_size >= minimum and (not extensions or path.suffix.lower() in extensions):
                                with open_read(path) as stream:
                                    record = File.snapshot(path, os.fstat(stream.fileno()))
                                sizes[record.size].append(record)
                        emit()
                    except OSError as exc:
                        errors.append((str(path), str(exc)))
        except InterruptedError:
            raise
        except OSError as exc:
            errors.append((str(current), str(exc)))

    def stage(buckets, partial):
        nonlocal total, done, phase_start, phase, current, duplicates
        candidates = [f for bucket in buckets.values() if len(bucket) > 1 for f in bucket]
        total = len(candidates) if partial else sum(f.size for f in candidates)
        phase = "Băm đầu và cuối" if partial else "Kiểm tra SHA-256"
        done = 0
        phase_start = time.monotonic()
        emit(True)
        def process(f):
            nonlocal current
            control.checkpoint()
            try:
                with lock:
                    current = f.path.parent
                with open_read(f.path) as stream:
                    f.verify(stream)
                    if not partial:
                        check_streams(f.path)
                    key = digest(stream, partial, control, None if partial else advance)
                if partial:
                    advance(1)
                return f, key, None
            except InterruptedError:
                raise
            except OSError as exc:
                return f, None, str(exc)
        groups = defaultdict(list)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for f, key, error in pool.map(process, candidates):
                if error:
                    errors.append((str(f.path), error))
                else:
                    bucket = groups[f.size, key]
                    with lock:
                        if bucket and not partial:
                            duplicates += 1
                        bucket.append(f)
        return groups
    groups = stage(stage(sizes, True), False)
    emit(True)
    return {key: files for key, files in groups.items() if len(files) > 1}, errors
