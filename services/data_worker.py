from collections.abc import Callable
from threading import Event
from typing import Any

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class _Signals(QObject):
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(object)


class _Task(QRunnable):
    def __init__(self, work: Callable[[], Any], signals: _Signals):
        super().__init__()
        self.work = work
        self.signals = signals
        self.done = Event()

    def run(self):
        try:
            result = self.work()
        except BaseException as e:  # reported by whoever started the task
            self.signals.failed.emit(e)
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.done.set()


class DataWorker:
    """Runs slow work in the background, so the window doesn't freeze."""

    def __init__(self):
        self.thread_pool = QThreadPool.globalInstance()
        self._running: set[_Signals] = set()  # keeps them alive until they were delivered

    def run(
        self,
        work: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_failure: Callable[[Exception], None],
    ) -> Event:
        """Start the work. One of the callbacks runs later, on the window's own thread.

        Returns an event that is set once the work itself is over.
        """
        signals = _Signals()
        self._running.add(signals)

        def deliver(callback, value):
            self._running.discard(signals)
            callback(value)

        signals.succeeded.connect(lambda result: deliver(on_success, result))
        signals.failed.connect(lambda error: deliver(on_failure, error))
        task = _Task(work, signals)
        self.thread_pool.start(task)
        return task.done

    def wait(self, timeout_ms: int) -> bool:
        """Give the tasks that are still running some time to end. Returns whether they did."""
        return self.thread_pool.waitForDone(timeout_ms)
