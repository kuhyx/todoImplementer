"""Keeps the server's memory near what it uses (kuhy, 2026-12-24: "use as little ram and cpu as needed").

glibc gives each busy thread its own arena and raises its own limits after each big buffer. The board has some
30 threads and reads files of many MB, so it held 766 MB of which 680 MB were free (measured 2026-12-24).
"""

from __future__ import annotations

import ctypes
import logging
import threading
from typing import Final

log = logging.getLogger("todoimpl.memory")
# <malloc.h>: the option numbers of mallopt.
M_TRIM_THRESHOLD: Final = -1
M_MMAP_THRESHOLD: Final = -3
M_ARENA_MAX: Final = -8
OPTIONS: Final = {
    M_ARENA_MAX: 2,  # Python threads allocate one at a time: more arenas only hold more free pages
    M_MMAP_THRESHOLD: 256 * 1024,  # a bigger buffer is its own mapping and leaves when it is freed
    M_TRIM_THRESHOLD: 1024 * 1024,
}
TRIM_EVERY: Final = 60.0  # seconds: free pages inside an arena go back too


def _libc() -> ctypes.CDLL | None:
    try:
        libc = ctypes.CDLL(None)
        libc.mallopt.argtypes, libc.malloc_trim.argtypes = (ctypes.c_int, ctypes.c_int), (ctypes.c_size_t,)
    except OSError, AttributeError:  # not glibc
        return None
    return libc


def tune(every: float = TRIM_EVERY) -> bool:
    """Set the limits (call before the first thread) and start the trimmer; False without glibc."""
    libc = _libc()
    if libc is None:
        log.info("memory: no glibc, nothing to tune")
        return False
    done = [libc.mallopt(option, value) == 1 for option, value in OPTIONS.items()]
    tick = threading.Event()

    def trim() -> None:
        while not tick.wait(every):
            libc.malloc_trim(0)

    threading.Thread(target=trim, name="memory-trim", daemon=True).start()
    return all(done)
