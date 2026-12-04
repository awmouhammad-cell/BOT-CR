"""Error types carrying a user-facing explanation and a suggested fix."""

from __future__ import annotations


class AxiomError(Exception):
    """Base error. ``solution`` is shown to the user next to the message."""

    def __init__(self, message: str, solution: str = ""):
        super().__init__(message)
        self.message = message
        self.solution = solution


class StartupError(AxiomError):
    pass


class CaptureError(AxiomError):
    pass
