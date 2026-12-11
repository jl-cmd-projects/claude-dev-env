"""Schedule transcript reads while a hook waits for its tool record."""

from collections.abc import Iterator
from pathlib import Path
from types import ModuleType


def _file_stamp(path: Path) -> tuple[int, int, int, int, int] | None:
    try:
        stamp = path.stat()
    except (OSError, ValueError):
        return None
    return stamp.st_dev, stamp.st_ino, stamp.st_size, stamp.st_mtime_ns, stamp.st_ctime_ns


def transcript_scans(
    transcript_path: object, limit_seconds: float, interval_seconds: float, clock: ModuleType
) -> Iterator[None]:
    """Request a read on entry, on change, and at the deadline.

    ::

        unchanged file  -> read, wait, read at deadline
        appended record -> read, wait, read on append

    Sample before each read so an append during parsing triggers another read.
    An unavailable stamp leaves each retry to the hook's own reader.
    """
    if not isinstance(transcript_path, (str, Path)) or not transcript_path:
        return
    deadline = clock.monotonic() + limit_seconds
    path = Path(transcript_path)
    before_read = _file_stamp(path)
    while True:
        yield
        if clock.monotonic() >= deadline:
            return
        while True:
            clock.sleep(interval_seconds)
            latest = _file_stamp(path)
            if latest is None or latest != before_read or clock.monotonic() >= deadline:
                before_read = latest
                break
