"""Live satellite observations for the AlgaDoc server."""

from .water import fetch


def water(request: dict) -> dict:
    """Return the live block. The server timestamps the combined response."""
    return fetch(request)["water"]
