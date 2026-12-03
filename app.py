import os
import sys
from collections import Counter, OrderedDict
from functools import partial
from pathlib import Path
from datetime import datetime

from PyQt6.QtCore import (QAbstractTableModel, QModelIndex, QObject, QRunnable, QSize,
                          Qt, QThread, QThreadPool, pyqtSignal)
from PyQt6.QtGui import QImageReader, QPixmap
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
                             QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QTableView,
                             QVBoxLayout, QWidget)
from review import install_review
from scanner import Control, FILTERS, scan

TITLE = "VHP Duplicate File Scanner"
CREDIT = "© 2026 VH Phước — Liên hệ: lienhe@vhphuoc.io.vn"
Role = Qt.ItemDataRole
Check = Qt.CheckState


class ScanJob(QThread):
    progress = pyqtSignal(object)
    result = pyqtSignal(object, object)
    failed = pyqtSignal(str)

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.control = Control()

    def run(self):
        try:
            self.result.emit(*scan(*self.args, control=self.control,
                                   report=lambda *r: self.progress.emit(r)))
        except Exception as exc:
            self.failed.emit(str(exc))


class PreviewSignals(QObject):
    loaded = pyqtSignal(int, object)


class Preview(QRunnable):
    def __init__(self, row, path, signals):
        super().__init__()
        self.row, self.path, self.signals = row, path, signals

    def run(self):
        reader = QImageReader(str(self.path))
        size = reader.size()
        if size.isValid() and size.width() * size.height() <= 64000000:
            reader.setScaledSize(size.scaled(64, 48, Qt.AspectRatioMode.KeepAspectRatio))
            reader.setAutoTransform(True)
            image = reader.read()
        else:
            image = None
        self.signals.loaded.emit(self.row, image)


class Results(QAbstractTableModel):
    headers = ["Chọn", "Nhóm", "Ảnh", "Tên tệp", "Đường dẫn đầy đủ", "Dung lượng (byte)", "Ngày sửa"]

    def __init__(self, groups):
        super().__init__()
        self.rows = [(i, f) for i, files in enumerate(groups.values(), 1) for f in files]
        self.size = Counter(i for i, f in self.rows)
        self.marked = Counter()
        self.selected = set()
        self.cache = OrderedDict()
        self.pending = set()
        self.signals = PreviewSignals()
        self.signals.loaded.connect(self.loaded)

    def loaded(self, row, image):
        self.pending.discard(row)
        self.cache[row] = QPixmap.fromImage(image) if image and not image.isNull() else None
        if len(self.cache) > 256:
            self.cache.popitem(last=False)
        index = self.index(row, 2)
        self.dataChanged.emit(index, index, [Role.DecorationRole])

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Role.DisplayRole:
            return self.headers[section]

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid() and index.column() == 0:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def data(self, index, role):
        if not index.isValid():
            return
        row, col = index.row(), index.column()
        group, f = self.rows[row]
        if role == Role.CheckStateRole and col == 0:
            return Check.Checked if f in self.selected else Check.Unchecked
        if role == Role.ToolTipRole:
            return str(f.path)
        if role == Role.DecorationRole and col == 2 and f.path.suffix.lower() in FILTERS["Ảnh"]:
            if row in self.cache:
                self.cache.move_to_end(row)
                return self.cache[row]
            if row not in self.pending:
                self.pending.add(row)
                QThreadPool.globalInstance().start(Preview(row, f.path, self.signals))
        if role == Role.DisplayRole:
            if col == 6:
                return datetime.fromtimestamp(f.modified / 1e9).strftime("%d/%m/%Y %H:%M:%S")
            return ["", str(group), "", f.path.name, str(f.path), f"{f.size:,}", ""][col]

    def setData(self, index, value, role):
        if role != Role.CheckStateRole or index.column() != 0:
            return False
        group, f = self.rows[index.row()]
        checked = value == Check.Checked.value
        if checked and f not in self.selected and self.marked[group] < self.size[group] - 1:
            self.selected.add(f)
            self.marked[group] += 1
        elif not checked and f in self.selected:
            self.selected.remove(f)
            self.marked[group] -= 1
        else:
            return False
        self.dataChanged.emit(index, index, [Role.CheckStateRole])
        return True


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(1080, 740)
        self.job = None
        self.groups = {}
        self.menuBar().addAction("Giới thiệu (About)", lambda: QMessageBox.about(self, TITLE, TITLE + "\n" + CREDIT))
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        heading = QLabel(TITLE)
        heading.setStyleSheet("font-size:24px;font-weight:bold;color:#19605e")
        layout.addWidget(heading)
        self.options = QWidget()
        form = QFormLayout(self.options)
        self.root = QLineEdit()
        pick = QPushButton("Chọn thư mục…")
        pick.clicked.connect(partial(self.choose, False))
        row = QHBoxLayout()
        row.addWidget(self.root)
        row.addWidget(pick)
        form.addRow("Ổ đĩa hoặc thư mục", row)
        self.kind = QComboBox()
        self.kind.addItems([*FILTERS, "Đuôi tự chọn"])
        self.ext = QLineEdit()
        self.ext.setPlaceholderText("Ví dụ: .zip, .rar")
        self.ext.setEnabled(False)
        self.kind.currentTextChanged.connect(lambda s: self.ext.setEnabled(s not in FILTERS))
        self.minimum = QSpinBox()
        self.minimum.setRange(0, 2**30)
        self.minimum.setValue(1)
        self.minimum.setSuffix(" MiB")
        filters = QHBoxLayout()
        for w in (self.kind, self.ext, QLabel("Dung lượng tối thiểu"), self.minimum):
            filters.addWidget(w)
        form.addRow("Loại tệp", filters)
        self.exclude = QPlainTextEdit()
        self.exclude.setMaximumHeight(48)
        self.exclude.setPlaceholderText("Mỗi dòng một đường dẫn thư mục")
        extra = QPushButton("Thêm thư mục…")
        extra.clicked.connect(partial(self.choose, True))
        exclusions = QHBoxLayout()
        exclusions.addWidget(self.exclude)
        exclusions.addWidget(extra)
        form.addRow("Loại trừ", exclusions)
        layout.addWidget(self.options)
        buttons = QHBoxLayout()
        self.start = QPushButton("Quét tệp trùng")
        self.pause = QPushButton("Tạm dừng")
        self.pause.setEnabled(False)
        self.start.clicked.connect(self.begin)
        self.pause.clicked.connect(self.toggle)
        buttons.addWidget(self.start)
        buttons.addWidget(self.pause)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.status = QLabel("Sẵn sàng")
        self.location = QLabel()
        self.location.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(self.location)
        self.tabs = QTabWidget()
        self.table = QTableView()
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.errors = QPlainTextEdit()
        self.errors.setReadOnly(True)
        self.tabs.addTab(self.table, "Kết quả")
        self.tabs.addTab(self.errors, "Tệp bỏ qua")
        layout.addWidget(self.tabs)
        self.footer = QHBoxLayout()
        self.footer.addWidget(QLabel(CREDIT))
        self.footer.addStretch()
        self.recycle = install_review(self)
        layout.addLayout(self.footer)
        self.display({}, [])
    
    def choose(self, exclude, _checked=False):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục")
        if folder:
            if exclude:
                self.exclude.appendPlainText(folder)
            else:
                self.root.setText(folder)

    def begin(self):
        path = Path(self.root.text().strip())
        if not path.is_absolute() or not path.is_dir():
            QMessageBox.warning(self, TITLE, "Hãy chọn đường dẫn thư mục hợp lệ.")
            return
        if path == Path(Path(os.environ["SystemRoot"]).anchor):
            if QMessageBox.question(self, TITLE, "Quét toàn bộ ổ hệ thống có thể mất nhiều thời gian. Tiếp tục?",
                                    defaultButton=QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        extensions = FILTERS.get(self.kind.currentText())
        if extensions is None:
            extensions = {"." + s.strip(".").lower() for s in self.ext.text().replace(",", " ").split()}
            if not extensions:
                QMessageBox.warning(self, TITLE, "Hãy nhập ít nhất một đuôi tệp.")
                return
        self.display({}, [])
        self.start.setEnabled(False)
        self.options.setEnabled(False)
        self.pause.setEnabled(True)
        self.job = ScanJob((path, self.minimum.value()*1048576, extensions,
                            self.exclude.toPlainText().splitlines()))
        self.job.progress.connect(self.progress)
        self.job.result.connect(self.display)
        self.job.failed.connect(self.status.setText)
        self.job.finished.connect(self.finished)
        self.job.start()

    def toggle(self):
        control = self.job.control
        if control.ready.is_set():
            control.ready.clear()
            self.pause.setText("Tiếp tục")
        else:
            control.ready.set()
            self.pause.setText("Tạm dừng")

    def progress(self, report):
        phase, directory, count, size, dup, eta = report
        remaining = "đang tính" if eta is None else f"{max(0, int(eta))} giây"
        self.status.setText(f"{phase}  •  {count:,} tệp  •  {size/1e9:.3f} GB  •  {dup} bản trùng  •  Còn lại trong bước: {remaining}")
        self.location.setText(directory)

    def display(self, groups, errors):
        self.groups = groups
        self.model = Results(groups)
        self.table.setModel(self.model)
        for col, width in enumerate((52, 52, 70, 180, 340, 130, 155)):
            self.table.setColumnWidth(col, width)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.errors.setPlainText("\n".join(f"{name} — {reason}" for name, reason in errors))
        self.tabs.setTabText(1, f"Tệp bỏ qua ({len(errors)})")
        if self.job:
            self.location.setText(f"Hoàn tất • {len(groups)} nhóm trùng")

    def finished(self):
        self.pause.setText("Tạm dừng")
        self.pause.setEnabled(False)
        self.options.setEnabled(True)
        self.start.setEnabled(True)

    def closeEvent(self, event):
        if self.recycle_job and self.recycle_job.isRunning():
            event.ignore()
            return
        if self.job and self.job.isRunning():
            self.job.control.stop()
            self.job.wait()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Window()
    window.show()
    sys.exit(app.exec())
