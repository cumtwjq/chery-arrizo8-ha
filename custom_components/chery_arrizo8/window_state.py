"""Interpret all four observed window codes for an aggregate switch."""

from __future__ import annotations

from typing import Any

WINDOW_KEYS = (
    "frontLeftWindowState", "frontRightWindowState",
    "backLeftWindowState", "backRightWindowState",
)


def any_window_open(status: dict[str, Any]) -> bool | None:
    """On if any window is open; off only if all four are confirmed shut."""
    values = [status.get(key) for key in WINDOW_KEYS]
    if any(str(value) in {"1", "3"} for value in values):
        return True
    if all(str(value) == "2" for value in values):
        return False
    if any(isinstance(value, (int, str)) and str(value).isdigit()
           and str(value) != "2" for value in values):
        return True
    return None
