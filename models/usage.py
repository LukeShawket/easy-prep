"""How the app is used, for the report on the Home page. It never leaves the computer."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from services.cancellation import TaskCancelled
from services.json_store import JsonStore

# What can be run
SQL = "sql"
TOOL = "tool"
IMPORT = "import"
EXPORT = "export"

# How that can end
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"

# Day -> group -> key -> amount
Days = dict[str, dict[str, dict[str, float]]]


@dataclass(frozen=True)
class UsageSummary:
    """The use of the app over a number of days."""

    days: int
    done: dict[str, int]  # SQL, TOOL, IMPORT or EXPORT -> how many went well
    failed: dict[str, int]
    area_seconds: list[tuple[str, float]]  # part of the app -> time, the most used first
    runs_per_day: list[tuple[date, int]]  # every day of the last ones, also without any
    average_session: float  # seconds
    top_table: str
    top_format: str

    ENOUGH_SECONDS = 60

    @property
    def success_rate(self) -> float | None:
        """Share of what was run that went well. Cancelled runs don't count."""
        done, failed = sum(self.done.values()), sum(self.failed.values())
        return done / (done + failed) if done + failed else None

    @property
    def has_enough(self) -> bool:
        """Whether there is something worth showing."""
        time = sum(seconds for _, seconds in self.area_seconds)
        return self.success_rate is not None or time >= self.ENOUGH_SECONDS


class UsageLog:
    """Counts what is used, per day. Kept in a small file apart from the user's databases."""

    KEEP_DAYS = 90
    REPORT_DAYS = 30
    CHART_DAYS = 14

    def __init__(self, path: Path | None = None):
        self.path = path or Path.home() / ".easyprep" / "usage.json"
        self._saved = self._read()
        self._new: Days = {}  # not in the file yet

    # --- Recording ---

    def add_session(self):
        self._add("app", "sessions", 1)

    def add_time(self, area: str | None, seconds: float):
        """Time that the app was in front. `area` is the part that was open, if it has a name."""
        self._add("app", "seconds", seconds)
        if area:
            self._add("time", area, seconds)

    def add_run(self, kind: str, outcome: str = DONE, count: int = 1):
        self._add(outcome, kind, count)

    def add_failure(self, kind: str, error: Exception | None = None, count: int = 1):
        """Something didn't end well, unless the error says that the user cancelled it."""
        self.add_run(kind, CANCELLED if isinstance(error, TaskCancelled) else FAILED, count)

    def add_tables(self, names: Iterable[str]):
        for name in names:
            self._add("tables", name, 1)

    def add_format(self, extension: str, count: int = 1):
        """A type of file that was imported or exported."""
        self._add("formats", extension.lstrip(".").lower(), count)

    def _add(self, group: str, key: str, amount: float):
        if amount > 0:
            keys = self._new.setdefault(date.today().isoformat(), {}).setdefault(group, {})
            keys[key] = keys.get(key, 0) + amount

    # --- Report ---

    def summary(self) -> UsageSummary:
        today = date.today()
        first = today - timedelta(days=self.REPORT_DAYS - 1)
        totals: dict[str, Counter] = {}
        per_day: Counter = Counter()
        for days in (self._saved, self._new):
            for day, groups in days.items():
                if not first <= date.fromisoformat(day) <= today:
                    continue
                for group, keys in groups.items():
                    totals.setdefault(group, Counter()).update(keys)
                    if group in (DONE, FAILED, CANCELLED):
                        per_day[day] += int(sum(keys.values()))

        def total(group: str) -> Counter:
            return totals.get(group, Counter())

        def top(group: str) -> str:
            return next((key for key, _ in total(group).most_common(1)), "")

        chart_days = [today - timedelta(days=back) for back in reversed(range(self.CHART_DAYS))]
        return UsageSummary(
            days=self.REPORT_DAYS,
            done={key: int(count) for key, count in total(DONE).items()},
            failed={key: int(count) for key, count in total(FAILED).items()},
            area_seconds=total("time").most_common(),
            runs_per_day=[(day, per_day[day.isoformat()]) for day in chart_days],
            average_session=total("app")["seconds"] / max(1, total("app")["sessions"]),
            top_table=top("tables"),
            top_format=top("formats"),
        )

    # --- Persistence ---

    def save(self) -> bool:
        """Add what is new to the file. Returns False if the disk refused it.

        The file is read again first, as another window of the app may have added to it.
        """
        if not self._new:
            return True
        days = self._read()
        for day, groups in self._new.items():
            for group, keys in groups.items():
                saved = days.setdefault(day, {}).setdefault(group, {})
                for key, amount in keys.items():
                    saved[key] = round(saved.get(key, 0) + amount, 1)
        oldest = (date.today() - timedelta(days=self.KEEP_DAYS)).isoformat()
        days = {day: groups for day, groups in days.items() if day >= oldest}
        if not JsonStore.write(self.path, {"days": days}):
            return False
        self._saved, self._new = days, {}
        return True

    def _read(self) -> Days:
        """What was saved, without anything that is unusable."""
        days = JsonStore.read(self.path).get("days")
        return {
            day: {
                group: {key: n for key, n in keys.items() if type(n) in (int, float) and n > 0}
                for group, keys in groups.items()
                if isinstance(keys, dict)
            }
            for day, groups in (days.items() if isinstance(days, dict) else ())
            if self._is_day(day) and isinstance(groups, dict)
        }

    @staticmethod
    def _is_day(text: str) -> bool:
        try:
            return date.fromisoformat(text).isoformat() == text
        except ValueError:
            return False
