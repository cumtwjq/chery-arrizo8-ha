"""Observed car lock code and user-facing switch direction."""

from __future__ import annotations


def is_unlocked(value: object) -> bool | None:
    """Vehicle reports 0=locked and 1=unlocked."""
    return {"0": False, "1": True}.get(str(value))


def command_for_target(value: object, target_unlocked: bool) -> str | None:
    """Return the necessary command, or None when already in target state."""
    current = is_unlocked(value)
    if current is None:
        raise ValueError("unknown vehicle lock state")
    if current == target_unlocked:
        return None
    return "unlock" if target_unlocked else "lock"
