"""Daily caps on paid API calls, shared by all visitors.

Sessions are free to create, so a per-session limit does not cap spending on a
public deployment. The counters live in memory and start over on a restart and
at midnight UTC.
"""

from datetime import UTC, date, datetime


class DailyLimitError(RuntimeError):
    """The daily budget is used up."""


class DailyBudget:
    def __init__(self) -> None:
        self._day: date | None = None
        self._used = 0

    def spend(self, amount: int, limit: int) -> None:
        """Take `amount` from today's budget, or raise. A limit of 0 means no cap."""
        today = datetime.now(UTC).date()
        if today != self._day:
            self._day, self._used = today, 0
        if limit and self._used + amount > limit:
            raise DailyLimitError(f"{self._used} of {limit} used today, {amount} more requested")
        self._used += amount


questions = DailyBudget()
chunks = DailyBudget()
