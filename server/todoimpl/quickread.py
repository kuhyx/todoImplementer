"""Read a small local file without giving the GIL away: the board's ~1000 reads per /api/board.

Every blocking call (`open`, `read`, `close`, `stat`) releases the GIL, and while another thread runs
Python code the reader waits for it again, up to the 5 ms switch interval each time. With a busy thread
beside it, a board of 25 ms of work took seconds that way (the GIL convoy). Here libc's open/read/close are
called through `ctypes.PyDLL`, whose calls keep the GIL: a page-cached run file costs microseconds, and the
reader goes on without a handoff. Fresh, never cached: every call reads the file as it is now.

Without a usable libc (another OS, no ctypes) it falls back to `os.open`/`os.read`/`os.close`.
"""

from __future__ import annotations

import ctypes
import errno as errnos
import os
import sys
import threading

CHUNK = 64 * 1024  # a run file is a few KiB; the biggest state.json ~80 KiB
_local = threading.local()


def _libc() -> tuple[object, object, object] | None:
    try:
        libc = ctypes.PyDLL(None, use_errno=True)  # PyDLL: the GIL stays held during the call
        c_open, c_read, c_close = libc.open, libc.read, libc.close
    except OSError, AttributeError:  # pragma: no cover - no libc symbols in this process
        return None
    c_open.argtypes, c_open.restype = [ctypes.c_char_p, ctypes.c_int], ctypes.c_int
    c_read.argtypes, c_read.restype = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t], ctypes.c_ssize_t
    c_close.argtypes, c_close.restype = [ctypes.c_int], ctypes.c_int
    return c_open, c_read, c_close


_LIBC = _libc() if os.name == "posix" else None
_FS_ENCODING, _FS_ERRORS = sys.getfilesystemencoding(), sys.getfilesystemencodeerrors()  # as os.fsencode
# O_NONBLOCK: no effect on a regular file, but a FIFO in a run dir fails at once instead of hanging the GIL.
_FLAGS = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)


def _fail(path: str | os.PathLike[str]) -> OSError:
    code = ctypes.get_errno()
    return OSError(code, os.strerror(code), os.fspath(path))  # FileNotFoundError for ENOENT, and so on


def _buffer() -> ctypes.Array[ctypes.c_char]:
    """Return this thread's read buffer (threads switch between bytecodes, so one buffer each)."""
    buf: ctypes.Array[ctypes.c_char] | None = getattr(_local, "buf", None)
    if buf is None:
        buf = _local.buf = ctypes.create_string_buffer(CHUNK)
    return buf


def read_bytes(path: str | os.PathLike[str]) -> bytes:
    """Return the file's bytes; raise OSError (FileNotFoundError, IsADirectoryError, ...) as `open` does."""
    if _LIBC is None:
        return _read_os(path)
    c_open, c_read, c_close = _LIBC
    name = path if type(path) is str else os.fspath(path)
    fd = c_open(name.encode(_FS_ENCODING, _FS_ERRORS) if type(name) is str else name, _FLAGS)  # type: ignore[operator]
    if fd < 0:
        raise _fail(path)
    try:
        buf, parts = _buffer(), []
        while True:
            got = c_read(fd, buf, CHUNK)  # type: ignore[operator]
            if got < 0:
                if ctypes.get_errno() == errnos.EINTR:
                    continue
                raise _fail(path)
            parts.append(ctypes.string_at(buf, got))
            if got < CHUNK:  # a short read of a regular file is its end
                return parts[0] if len(parts) == 1 else b"".join(parts)
    finally:
        c_close(fd)  # type: ignore[operator]


def _read_os(path: str | os.PathLike[str]) -> bytes:
    """Read portably: three syscalls for a small file (`open().read()` makes six)."""
    fd = os.open(path, _FLAGS)
    try:
        parts = []
        while chunk := os.read(fd, CHUNK):
            parts.append(chunk)
            if len(chunk) < CHUNK:
                break
        return b"".join(parts)
    finally:
        os.close(fd)
