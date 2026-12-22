import ctypes
import sys

import pyarrow as pa


def release_memory():
    """Give memory that is no longer used back to the system, after a large table was let go."""
    pa.default_memory_pool().release_unused()
    if sys.platform.startswith("linux"):  # keeps freed memory for itself otherwise
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (OSError, AttributeError):  # another C library than glibc
            pass
