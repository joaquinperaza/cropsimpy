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
from typing import TypeVar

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
        # The messages of the SEASINIT of the crop, while the plant is made (`crop_season`)
        self.crop_season: HeldMessages | None = None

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
        # WARNING writes no date of the year 0 or before (see `cropsimpy.core.dates.Undated`)
        yrdoy = 0 if kind == "WARNING" and control.yrdoy < 1000 else control.yrdoy
        self.messages.append(Message(kind, errkey.strip(), yrdoy, control.run, list(lines)))


@contextmanager
def switches_of(idetl: str) -> Iterator[None]:
    """Write the messages of the block with the verbosity ``idetl``, not with that of the run.

    ``INFO`` and ``WARNING`` read it from the stored switches (``GET(ISWITCH)``). Until
    ``IPSIM`` stores those of a run, the input module writes its messages (those of
    ``MAKEFILEW`` and ``IPPLNT``) with the switches of the run before.
    """
    log = _LOG.get()
    if not isinstance(log, MessageLog):
        yield
        return
    own, log.idetl = log.idetl, idetl
    try:
        yield
    finally:
        log.idetl = own


class HeldMessages:
    """Messages kept to be written later, when DSSAT writes them.

    A module that reads its inputs before its Fortran routine does (when the plant is made,
    not when the season starts) sends its messages here (`collect`) and gives them to the log
    of the simulation at the moment of the Fortran call (`release`), which dates them.
    """

    def __init__(self) -> None:
        outer = _LOG.get()
        self.control = outer.control if outer is not None else Control()
        self.calls: list[tuple[str, str, list[str], int]] = []

    def add(self, kind: str, errkey: str, lines: Sequence[str], errcode: int = 0) -> None:
        self.calls.append((kind, errkey, list(lines), errcode))

    def release(self) -> None:
        """Give the messages to the log of the simulation that is running."""
        calls, self.calls = self.calls, []
        log = _LOG.get()
        if log is not None:
            for call in calls:
                log.add(*call)


_LOG: ContextVar["MessageLog | HeldMessages | None"] = ContextVar(
    "cropsimpy_message_log", default=None
)


_Log = TypeVar("_Log", MessageLog, HeldMessages)


@contextmanager
def collect(log: _Log) -> Iterator[_Log]:
    """Send the messages of the modules to ``log`` while the block runs."""
    token = _LOG.set(log)
    try:
        yield log
    finally:
        _LOG.reset(token)


@contextmanager
def crop_season() -> Iterator[None]:
    """Keep the messages of the block until PLANT starts the season (``SEASINIT``).

    LAND calls PLANT after the weather and the soil, but the plant is made before them, with
    the parts that a crop model starts then: the pests (IPPROG) and the root zone of the P
    model (RTSOLV). `hold_crop_season` opens the log for them and `start_crop_season` writes
    them. Otherwise, the messages go to the log at once.
    """
    log = _LOG.get()
    held = log.crop_season if isinstance(log, MessageLog) else None
    if held is None:
        yield
        return
    with collect(held):
        yield


def hold_crop_season() -> None:
    """Keep the messages of `crop_season` from now until `start_crop_season`."""
    log = _LOG.get()
    if isinstance(log, MessageLog):
        log.crop_season = HeldMessages()


def start_crop_season() -> None:
    """Write the messages kept since `hold_crop_season`: PLANT starts the season."""
    log = _LOG.get()
    if isinstance(log, MessageLog) and log.crop_season is not None:
        held, log.crop_season = log.crop_season, None
        held.release()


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


def error_code(errcode: int, errkey: str) -> None:
    """End the run on this day with an error code (``ErrorCode`` of ``Utilities/ERROR.for``).

    The control variable of the run takes the code, which the reports of the end of the season
    read, and WARNING.OUT tells that the run is terminated. The caller sets the last day of the
    season. DSSAT-CSM stops instead in a sequence (run modes ``F`` and ``Q``).
    """
    control = current_control()
    if control is None:
        return
    control.errcode = errcode
    if control.rnmode in ("F", "Q"):
        raise RuntimeError(
            f"{errkey.strip()}: error {errcode} in a run of a sequence, in which DSSAT-CSM stops"
        )
    warning(errkey, [f"Run{control.run:8d} will be terminated."])


def current_control() -> Control | None:
    """Return the control variable of the simulation that is running, if one is."""
    log = _LOG.get()
    return log.control if log is not None else None


def current_log() -> MessageLog | None:
    """Return the log of the simulation that is running, if one is."""
    log = _LOG.get()
    return log if isinstance(log, MessageLog) else None
