from datetime import datetime
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel, QMessageBox,
                             QPushButton, QPlainTextEdit, QVBoxLayout)
from cleanup import execute, plan


class RecycleJob(QThread):
    result = pyqtSignal(object, object)
    failed = pyqtSignal(str)

    def __init__(self, groups, selected, manifest):
        super().__init__()
        self.args = groups, selected, manifest

    def run(self):
        try:
            self.result.emit(*execute(*self.args))
        except Exception as exc:
            self.failed.emit(str(exc))


def install_review(window):
    action = QPushButton("Xem lại và chuyển vào Thùng rác…")
    window.footer.addWidget(action)
    window.recycle_job = None

    def review():
        selected = frozenset(window.model.selected)
        if not selected:
            QMessageBox.information(window, window.windowTitle(), "Hãy đánh dấu tệp muốn chuyển vào Thùng rác.")
            return
        actions = plan(window.groups, selected)
        dialog = QDialog(window)
        dialog.setWindowTitle("Xác nhận danh sách")
        layout = QVBoxLayout(dialog)
        size = sum(f.size for f in selected)
        layout.addWidget(QLabel(f"Chuyển {len(selected)} tệp vào Thùng rác • Tổng {size:,} byte ({size/1048576:.2f} MiB)"))
        paths = QPlainTextEdit()
        paths.setReadOnly(True)
        paths.setPlainText("\n\n".join(f"Chuyển: {t.path}\nGiữ lại: {k.path}" for t, k, _ in actions))
        layout.addWidget(paths)
        layout.addWidget(QLabel("Ứng dụng sẽ ghi CSV trước khi chuyển tệp đầu tiên."))
        buttons = QDialogButtonBox()
        yes = buttons.addButton("Xác nhận và lưu CSV…", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = buttons.addButton("Hủy", QDialogButtonBox.ButtonRole.RejectRole)
        yes.setAutoDefault(False)
        cancel.setDefault(True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(760, 360)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        filename = "VHP-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:6] + ".csv"
        manifest, _ = QFileDialog.getSaveFileName(window, "Lưu danh sách vào tệp CSV mới",
                                                  str(Path.home() / filename), "CSV (*.csv)")
        if not manifest:
            return
        window.setEnabled(False)
        window.status.setText("Đang ghi CSV, kiểm tra lại nội dung và chuyển tệp…")
        job = RecycleJob(window.groups, selected, manifest)
        window.recycle_job = job

        def done(moved, errors):
            # A failed verification also invalidates the previous scan.
            window.display({}, errors)
            window.location.setText(f"Danh sách đã xuất: {manifest}")
            window.status.setText(f"Đã chuyển {len(moved)}/{len(selected)} tệp vào Thùng rác. Quét lại để cập nhật.")

        job.result.connect(done)
        job.failed.connect(lambda msg: window.status.setText("Không thể thực hiện: " + msg))
        job.finished.connect(lambda: window.setEnabled(True))
        job.start()
    action.clicked.connect(review)
    return action
