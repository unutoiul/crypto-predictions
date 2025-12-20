"""Coin service layer for retrieving tracked coins.

This abstracts the source of coin configuration, making it easier to swap
implementations (e.g., database, external API) and to keep the FastAPI
router thin.
"""

from .config import TRACKED_ALTCOINS


def get_tracked_coins() -> list:
    """Return the list of altcoins that the system tracks.

    The values are read from the environment via ``config.py`` which loads
    ``TRACKED_ALTCOINS`` from ``.env``.  A copy is returned to avoid callers
    mutating the original list.
    """
    # Ensure we always return a new list instance
    return list(TRACKED_ALTCOINS)
