import tempfile
import time
import unittest
from pathlib import Path
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication
from app import Window, Role, Check

class UiTest(unittest.TestCase):
    def test_scan_responsive(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            root = Path(directory)
            for i in range(9998):
                (root / f"sample{i}").write_bytes(i.to_bytes(8, "little"))
            image = QImage(12, 12, QImage.Format.Format_RGB32)
            image.fill(QColor("red"))
            for name in ("a.png", "b.png"):
                self.assertTrue(image.save(str(root / name)))
            w = Window()
            w.show()
            w.root.setText(directory)
            w.minimum.setValue(0)
            ticks = []
            timer = QTimer()
            timer.timeout.connect(lambda: ticks.append(time.monotonic()))
            timer.start(10)
            w.start.click()
            w.pause.click()
            QTimer.singleShot(80, w.pause.click)
            deadline = time.monotonic() + 90
            while not w.start.isEnabled() or not w.model.cache:
                app.processEvents()
                time.sleep(.002)
                self.assertLess(time.monotonic(), deadline, w.status.text())
            self.assertGreater(len(ticks), 8)
            self.assertLess(max(b-a for a,b in zip(ticks,ticks[1:])), 1)
            self.assertEqual(w.model.rowCount(), 2)
            self.assertIn("10,000", w.status.text())
            self.assertTrue(any(w.model.cache.values()))
            for row, expected in enumerate((True, False)):
                self.assertEqual(w.model.setData(w.model.index(row, 0), Check.Checked.value,
                                                 Role.CheckStateRole), expected)
            timer.stop()
            w.close()

if __name__ == "__main__":
    unittest.main()
