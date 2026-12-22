"""Measures the app's memory while it imports, switches tables and runs queries.

    python tools/profile_memory.py            # makes its own files to test with
    python tools/profile_memory.py book.xlsx  # or uses yours

Needs psutil (pip install psutil). Starts the real app without a window on screen,
and with an empty home folder, so your own settings and recent files stay as they are.
"""

import gc
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
MB = 1024 * 1024


class Meter:
    """Prints the memory after each step, and the most that it used on the way."""

    def __init__(self):
        self.process = psutil.Process()
        self.peak = 0
        threading.Thread(target=self._watch, daemon=True).start()
        print(f"{'step':<44}{'seconds':>9}{'after':>10}{'peak':>10}")

    def _watch(self):
        while True:
            self.peak = max(self.peak, self.process.memory_info().rss)
            time.sleep(0.01)

    def step(self, label: str, action):
        self.peak = 0
        start = time.perf_counter()
        action()
        seconds = time.perf_counter() - start
        gc.collect()
        now = self.process.memory_info().rss
        print(f"{label:<44}{seconds:>9.2f}{now / MB:>7.0f} MB{max(self.peak, now) / MB:>7.0f} MB")


def make_files(folder: Path) -> tuple[Path, Path]:
    import duckdb
    from openpyxl import Workbook

    print("Making files to test with...")
    book = Workbook(write_only=True)
    for title in ("orders", "refunds", "stores"):
        sheet = book.create_sheet(title)
        sheet.append(["id", "customer", "city", "price", "note"])
        for i in range(100_000):
            sheet.append([i, f"customer {i}", ("Rome", "Oslo")[i % 2], i * 1.5, f"note {i * 7}"])
    book.save(folder / "book.xlsx")
    csv = folder / "big.csv"
    duckdb.connect().execute(
        "COPY (SELECT range AS id, 'customer ' || range AS customer, range * 1.5 AS price "
        f"FROM range(3000000)) TO '{csv.as_posix()}'"
    )
    return folder / "book.xlsx", csv


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(folder / "home")
        paths = [Path(path) for path in sys.argv[1:]] or make_files(folder)

        from PyQt6.QtWidgets import QApplication

        from app import EasyPrepWindow
        from views.import_dialog import ImportDialog

        ImportDialog.exec = lambda dialog: True  # import everything
        qt_app = QApplication([])
        meter = Meter()
        window = EasyPrepWindow()
        window.show()
        controller = window.controller

        def wait():
            while controller._is_busy:
                qt_app.processEvents()
                time.sleep(0.002)
            qt_app.processEvents()

        def run(sql: str):
            controller.run_sql_query(sql)
            wait()

        meter.step("app started", qt_app.processEvents)
        for path in paths:
            meter.step(f"open {path.name}", lambda: (controller.parse_file(str(path)), wait()))
            for table in controller.work_space.tables()[:5]:
                meter.step(f"  show {table.name}", lambda: controller.open_relation(table))
            table = controller.work_space.tables()[0].sql_ref
            meter.step("  count rows with SQL", lambda: run(f"SELECT COUNT(*) FROM {table}"))
            meter.step("  SELECT every row", lambda: run(f"SELECT * FROM {table}"))
            meter.step("  the same query again", lambda: run(f"SELECT * FROM {table}"))
            meter.step("  a statement without rows", lambda: run("SET threads = 2"))
        window.close()


if __name__ == "__main__":
    main()
