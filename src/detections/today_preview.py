"""Воспроизводимые данные для просмотра фруктового дневника."""

from dataclasses import dataclass
from datetime import date, time, timedelta

from .fruits import FRUITS, fruit_icon, fruit_icons

PREVIEW_DATE = date(2026, 12, 2)
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


@dataclass(frozen=True)
class Snack:
    id: int
    day: date
    time: time
    fruits: tuple[str, ...]
    photo_file: str

    @property
    def title(self) -> str:
        return ", ".join(FRUITS[fruit] for fruit in self.fruits)

    @property
    def photo(self) -> str:
        return f"detections/images/{self.photo_file}"

    @property
    def fruit_icons(self) -> list[dict[str, str]]:
        return fruit_icons(self.fruits)


DEMO_SNACKS = (
    Snack(2, PREVIEW_DATE, time(16, 20), ("pear",), "snack-pear-photo.webp"),
    Snack(1, date(2026, 11, 30), time(11, 15), ("apple",), "apple.webp"),
)


def preview_context(*, empty: bool) -> dict[str, object]:
    """Собрать прогресс и коллекцию из тех же записей, что и дневник."""
    snacks = () if empty else DEMO_SNACKS
    context = week_context(
        PREVIEW_DATE,
        {snack.day for snack in snacks},
        {fruit for snack in snacks for fruit in snack.fruits},
    )
    context["today_snacks"] = [
        snack for snack in snacks if snack.day == PREVIEW_DATE
    ]
    return context


def week_context(
    current_day: date, recorded_days: set[date], unlocked: set[str]
) -> dict[str, object]:
    """Собрать семь календарных отметок для выбранной даты."""
    week_start = current_day - timedelta(days=current_day.weekday())
    week_dates = [week_start + timedelta(days=i) for i in range(len(WEEKDAYS))]
    completed = recorded_days.intersection(week_dates)
    return {
        "current_day": current_day,
        "completed_days": len(completed),
        "weekdays": [
            {
                "label": day,
                "completed": day_date in completed,
                "today": day_date == current_day,
            }
            for day, day_date in zip(WEEKDAYS, week_dates, strict=True)
        ],
        "fruits": [
            {
                "name": name,
                "icon": fruit_icon(fruit, unlocked=fruit in unlocked),
                "unlocked": fruit in unlocked,
            }
            for fruit, name in FRUITS.items()
        ],
    }
