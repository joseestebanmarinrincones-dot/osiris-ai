from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal


class Task(QObject):
    done = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, fn: Callable[[], object], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="osiris-task")
        self._thread.start()

    def _run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.done.emit(result)
        finally:
            self.finished.emit()


def run_task(
    parent: QObject,
    fn: Callable[[], object],
    on_done: Callable[[object], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    keep: list | None = None,
) -> Task:
    task = Task(fn, parent)
    if on_done:
        task.done.connect(on_done)
    if on_error:
        task.failed.connect(on_error)
    if keep is not None:
        keep.append(task)

        def cleanup() -> None:
            try:
                keep.remove(task)
            except ValueError:
                pass
            task.deleteLater()

        task.finished.connect(cleanup)
    task.start()
    return task
