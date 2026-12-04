"""HolidayCalendar loaded from data/holidays/*.json, weekend rules."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DEFAULT_HOLIDAY_DIR = Path("data/holidays")


@dataclass(frozen=True, slots=True)
class HolidayCalendar:
    """A trading calendar: which weekdays are weekends, plus a set of holidays.

    Holiday data is pure input (loaded from JSON) — this class never
    hardcodes a date.
    """

    name: str
    weekend: frozenset[int]  # date.weekday() values: 0=Monday ... 6=Sunday
    holidays: frozenset[date]

    def is_business_day(self, day: date) -> bool:
        return day.weekday() not in self.weekend and day not in self.holidays

    def is_holiday(self, day: date) -> bool:
        return not self.is_business_day(day)


def load_calendar(name: str, data_dir: Path | str = DEFAULT_HOLIDAY_DIR) -> HolidayCalendar:
    """Load and merge every `data_dir/<name>_*.json` file into one calendar.

    Each file covers one year (so adding a year is "drop in a new JSON
    file", never a code change). All files for a calendar must agree on
    `weekend`.
    """
    directory = Path(data_dir)
    paths = sorted(directory.glob(f"{name}_*.json"))
    if not paths:
        raise FileNotFoundError(f"no holiday files found for calendar '{name}' in {directory}")

    weekend: frozenset[int] | None = None
    holidays: set[date] = set()

    for path in paths:
        payload = json.loads(path.read_text())
        file_weekend = frozenset(payload["weekend"])
        if weekend is None:
            weekend = file_weekend
        elif weekend != file_weekend:
            raise ValueError(
                f"calendar '{name}': {path.name} has weekend={sorted(file_weekend)}, "
                f"conflicting with {sorted(weekend)} from an earlier file"
            )
        for entry in payload["holidays"]:
            holidays.add(date.fromisoformat(entry["date"]))

    assert weekend is not None  # at least one path, so the loop ran
    return HolidayCalendar(name=name, weekend=weekend, holidays=frozenset(holidays))
