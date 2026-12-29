"""Decides when a card comes back. Every right answer makes the wait longer, a wrong one starts over."""

from datetime import datetime, timedelta

DAYS = [0, 1, 3, 7, 14, 30, 60]


def answered(step: int, correct: bool, now: datetime) -> tuple[int, datetime]:
    """The card's new step and the moment it is due again."""
    if not correct:
        return 0, now + timedelta(minutes=10)
    step = min(step + 1, len(DAYS) - 1)
    return step, now + timedelta(days=DAYS[step])
