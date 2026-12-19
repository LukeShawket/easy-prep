from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class WorkerSignals(QObject):
    started = pyqtSignal(str)
    finished = pyqtSignal(str)
    error = pyqtSignal(str)
    result = pyqtSignal(object)


class _TaskRunnable(QRunnable):
    def __init__(self, tasks, signals: WorkerSignals, p_text: str, c_text: str):
        super().__init__()
        self.tasks = tasks if isinstance(tasks, list) else [tasks]
        self.signals = signals
        self.p_text = p_text
        self.c_text = c_text

    def run(self):
        self.signals.started.emit(self.p_text or "Working...")
        try:
            last_result = None
            for task in self.tasks:
                last_result = task()
            self.signals.result.emit(last_result)
            self.signals.finished.emit(self.c_text or "Ready")
        except Exception as e:
            self.signals.error.emit(str(e))
            self.signals.finished.emit(f"Error: {e}")


class DataWorker:
    def __init__(self):
        self.thread_pool = QThreadPool.globalInstance()

    def run(self, tasks, progress=None, done=None, on_error=None, p_text="", c_text=""):
        signals = WorkerSignals()

        if progress:
            signals.started.connect(lambda msg: progress(msg, True))
            signals.finished.connect(lambda msg: progress(msg, False))
        if done:
            signals.finished.connect(lambda _: done())
        if on_error:
            signals.error.connect(on_error)

        runnable = _TaskRunnable(tasks, signals, p_text, c_text)
        # Keep a reference on the runnable so Qt doesn't garbage-collect signals mid-flight
        runnable._signals_ref = signals
        self.thread_pool.start(runnable)

