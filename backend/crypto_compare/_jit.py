"""Optional Numba acceleration.

The hot loops (bar-by-bar strategy simulation, VAR bootstrap) are plain Python
functions that Numba compiles when it is installed. Without Numba the same code runs
unmodified, only slower, so the engine never depends on it for correctness.
Set ``CC_DISABLE_NUMBA=1`` to force the pure-Python path.
"""
from __future__ import annotations

import os

HAVE_NUMBA = False

if os.getenv("CC_DISABLE_NUMBA") != "1":
    try:
        from numba import njit as _njit

        HAVE_NUMBA = True
    except Exception:  # pragma: no cover - depends on the environment
        HAVE_NUMBA = False


def njit(func):
    """Compile ``func`` with Numba (cached on disk) when available; otherwise return it as is."""
    if HAVE_NUMBA:
        return _njit(cache=True, nogil=True)(func)
    return func
