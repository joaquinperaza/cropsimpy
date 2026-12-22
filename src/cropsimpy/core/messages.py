"""The warnings and notes of a simulation (``WARNING.OUT`` and ``INFO.OUT``).

DSSAT-CSM's modules call ``WARNING`` or ``INFO`` with the name of the routine (``ERRKEY``) and
the lines of a message; the message is written with the date of the control variable, the day
being simulated (0 before the first day). cropsimpy keeps them as `Message` records in
`SimulationResult.messages`.

A translated routine calls `warning` or `info` as the Fortran calls ``WARNING`` or ``INFO``.
The messages go to the log that the simulation driver opened with `collect`; outside a
simulation they are dropped.

Fortran source: ``Utilities/Warning.for`` and ``Utilities/Info.for``.
"""

import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from cropsimpy.core.control import Control
from cropsimpy.io.serialization import JsonMixin


@dataclass
class Message(JsonMixin):
    """A message of ``WARNING.OUT`` or of ``INFO.OUT``."""

    kind: str  # "WARNING" or "INFO"
    errkey: str  # routine that wrote it, e.g. "IPWTH"
    yrdoy: int  # day being simulated, YYYYDDD; 0 before the simulation starts
    run: int  # number of the run
    lines: list[str] = field(default_factory=list)  # the lines of the message

    @property
    def text(self) -> str:
        """The message as DSSAT writes it, without its date line."""
        return "\n".join(self.lines)


class MessageLog:
    """Where the messages of a simulation go, dated by the control variable.

    ``idetl`` is the verbosity of the outputs (``VBOSE`` of the simulation controls): DSSAT
    writes no ``INFO.OUT`` with ``0`` or ``N``, and no ``WARNING.OUT`` with ``0``.
    """

    def __init__(
        self, control: Control, messages: list[Message] | None = None, idetl: str = "Y"
    ) -> None:
        self.control = control
        self.messages: list[Message] = messages if messages is not None else []
        self.idetl = idetl
        self.warned: set[int] = set()  # The runs that have had a warning
        # Called before the first warning of a run: WARNING then updates the header of the run
        # in a seasonal run (MULTIRUN), which the overview of the run may show.
        self.first_warning_hook: Callable[[], None] | None = None

    def add(self, kind: str, errkey: str, lines: Sequence[str], errcode: int = 0) -> None:
        if kind == "INFO" and self.idetl in ("0", "N"):
            return
        if (
            kind == "WARNING"
            and self.idetl == "0"
            and self.control.run not in self.warned
            and self.control.errcode <= 0
            and errcode <= 0
        ):
            # WARNING opens the file for a run at its first message (FIRST); with VBOSE = 0 it
            # does so only when the control variable in store (GET) has an error code. From
            # then on it writes every warning of the run.
            return
        if kind == "WARNING" and self.control.run not in self.warned:
            self.warned.add(self.control.run)
            if self.first_warning_hook is not None:
                self.first_warning_hook()
        control = self.control
        self.messages.append(Message(kind, errkey.strip(), control.yrdoy, control.run, list(lines)))


_LOG: ContextVar[MessageLog | None] = ContextVar("cropsimpy_message_log", default=None)


@contextmanager
def collect(log: MessageLog) -> Iterator[MessageLog]:
    """Send the messages of the modules to ``log`` while the block runs."""
    token = _LOG.set(log)
    try:
        yield log
    finally:
        _LOG.reset(token)


def message_path(path: str, width: int = 78) -> str:
    """Fit a file name in a DSSAT message field even in a deep checkout."""
    if len(path) <= width:
        return path
    try:
        relative = os.path.relpath(path)
    except (OSError, ValueError):  # Inaccessible working directory or a different drive
        pass
    else:
        if len(relative) <= width:
            return relative
    return os.path.basename(path)[:width]


def warning(errkey: str, lines: Sequence[str], errcode: int = 0) -> None:
    """Record a warning, as ``CALL WARNING(ICOUNT, ERRKEY, MESSAGE)`` writes it.

    ``errcode`` is the error code of a control variable that the caller has just stored
    (``PUT``) and that is not the one of the main program: WARNING reads the stored one.
    """
    log = _LOG.get()
    if log is not None:
        log.add("WARNING", errkey, lines, errcode)


def info(errkey: str, lines: Sequence[str]) -> None:
    """Record a note, as ``CALL INFO(ICOUNT, ERRKEY, MESSAGE)`` writes it."""
    log = _LOG.get()
    if log is not None:
        log.add("INFO", errkey, lines)


def current_control() -> Control | None:
    """Return the control variable of the simulation that is running, if one is."""
    log = _LOG.get()
    return log.control if log is not None else None


def current_log() -> MessageLog | None:
    """Return the log of the simulation that is running, if one is."""
    return _LOG.get()
