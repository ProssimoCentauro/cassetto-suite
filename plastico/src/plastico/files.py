"""Saving a file whole: the new text goes to a file beside it, which then takes its place in one step.

Windows refuses that step while anyone has the old file open (an antivirus, a sync or backup program, another part of
the app reading it), usually for a few milliseconds: so it is tried again for a short time. Every save of the world,
and of the suite's project and settings, goes through `save_file`."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

PATIENCE = 2.0               # seconds a busy file is waited for
BUSY_ERRORS = (5, 32, 33)    # Windows: access denied, sharing violation, lock violation

_locks: dict[str, threading.Lock] = {}


class FileBusy(OSError):
    """A file that stayed busy: nothing was saved, and what it held before is still there."""


def save_file(path: Path, data: str | bytes) -> None:
    """Writes `data` in place of what `path` holds: all of it, or nothing (FileBusy, or the system's own error)."""
    path = Path(path)
    # one save of a file at a time: while one waits, a later one mustn't overtake it and then be overwritten by it
    with _locks.setdefault(os.path.normcase(os.path.abspath(path)), threading.Lock()):
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")      # another Cassetto's save has a name of its own
        try:
            if isinstance(data, str):
                tmp.write_text(data, encoding="utf-8")
            else:
                tmp.write_bytes(data)
            _replace(tmp, path)
        except BaseException:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass             # busy too: the first error is the one to tell
            raise


def _replace(tmp: Path, path: Path) -> None:
    end, pause = time.monotonic() + PATIENCE, 0.005
    while True:
        try:
            os.replace(tmp, path)
            return
        except OSError as e:
            # a file or folder nobody may write never frees itself: say so at once
            if getattr(e, "winerror", None) not in BUSY_ERRORS or path.is_dir() or (path.exists() and not os.access(path, os.W_OK)):
                raise
            if time.monotonic() >= end:
                raise FileBusy(f"Can't save {path.name}: another program is using it (an antivirus, a sync or a backup, "
                               "perhaps). What was saved before is still there. Try again in a moment.") from e
        time.sleep(pause)
        pause = min(pause * 2, 0.1)
