"""Ячейки годового календаря с понедельника по воскресенье."""

from dataclasses import dataclass
from datetime import date

from .queries import DaySummary


MONTHS = (
    "Янв",
    "Фев",
    "Мар",
    "Апр",
    "Май",
    "Июн",
    "Июл",
    "Авг",
    "Сен",
    "Окт",
    "Ноя",
    "Дек",
)
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


@dataclass(frozen=True)
class CalendarDay:
    day: date
    snacks: int

    @property
    def level(self) -> int:
        return min(self.snacks, 4)

    @property
    def week_column(self) -> int:
        first = date(self.day.year, 1, 1)
        return ((self.day - first).days + first.weekday()) // 7 + 2


def calendar_days(year: int, days: list[DaySummary]) -> list[CalendarDay]:
    snacks_by_day = {item.day: item.snacks for item in days}
    return [
        CalendarDay(day, snacks_by_day.get(day, 0))
        for day in map(
            date.fromordinal,
            range(
                date(year, 1, 1).toordinal(),
                date(year, 12, 31).toordinal() + 1,
            ),
        )
    ]
