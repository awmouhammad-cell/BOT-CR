"""Runs startup steps without freezing the launch animation.

Worker steps run in a background thread; UI steps (widget creation) run on the
Qt main thread between animation frames. Each step has a timeout so a hung
step can never block AXIOM forever.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer, Signal

from ..core.context import AppContext
from ..core.startup import Step, StepResult, run_step

log = logging.getLogger("axiom.ui.startup")


class StartupRunner(QObject):
    step_started = Signal(int, int, str)        # index, total, label
    step_finished = Signal(object)              # StepResult
    failed = Signal(object)                     # StepResult (critical)
    finished = Signal(list)                     # list[StepResult]

    def __init__(self, ctx: AppContext, steps: list[Step], parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.steps = steps
        self.results: list[StepResult] = []
        self._index = 0
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="axiom-startup")
        self._future: Future | None = None
        self._deadline = 0.0
        self._poll = QTimer(self)
        self._poll.setInterval(10)
        self._poll.timeout.connect(self._check)

    @property
    def progress(self) -> float:
        return self._index / max(1, len(self.steps))

    def start(self) -> None:
        self._index = 0
        self.results.clear()
        QTimer.singleShot(0, self._next)

    def retry(self) -> None:
        """Retry the failed step and continue."""
        QTimer.singleShot(0, self._next)

    def _next(self) -> None:
        if self._index >= len(self.steps):
            self._pool.shutdown(wait=False)
            self.finished.emit(self.results)
            return
        step = self.steps[self._index]
        self.step_started.emit(self._index, len(self.steps), step.label)
        if step.ui_thread:
            # Let the animation paint one frame before blocking work on the UI thread.
            QTimer.singleShot(16, lambda: self._done(run_step(step, self.ctx)))
        else:
            self._future = self._pool.submit(run_step, step, self.ctx)
            self._deadline = time.monotonic() + step.timeout_s
            self._poll.start()

    def _check(self) -> None:
        step = self.steps[self._index]
        if self._future is not None and self._future.done():
            self._poll.stop()
            res = self._future.result()
            self._future = None
            self._done(res)
        elif time.monotonic() > self._deadline:
            self._poll.stop()
            self._future = None  # the thread is abandoned; its result will be ignored
            log.error("Étape « %s » : délai de %.0f s dépassé.", step.label, step.timeout_s)
            # A fresh pool so a stuck worker cannot block the following steps.
            self._pool.shutdown(wait=False)
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="axiom-startup")
            self._done(StepResult(step, False, f"Délai de {step.timeout_s:.0f} s dépassé.",
                                  step.timeout_s, step.solution))

    def _done(self, res: StepResult) -> None:
        self.step_finished.emit(res)
        if not res.ok and res.step.critical:
            self.failed.emit(res)
            return
        if not res.ok:
            self.ctx.startup_warnings.append(f"{res.step.label} {res.message}")
        self.results.append(res)
        self._index += 1
        self._next()
