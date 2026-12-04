"""Воспроизводимые данные для просмотра страницы «Сегодня»."""

from dataclasses import dataclass
from datetime import date, time

PREVIEW_DATE = date(2026, 12, 2)
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
FRUITS = {
    "apple": "Яблоко",
    "banana": "Банан",
    "pear": "Груша",
    "orange": "Апельсин",
}
FRUIT_ICONS = "detections/images/fruits"
FRUIT_ICON_FILES = {
    "apple": ("apple.svg", "apple-gray.svg"),
    "banana": ("banan.png", "banan-gray.png"),
    "pear": ("pear.svg", "pear-gray.svg"),
    "orange": ("orange.svg", "orange-gray.svg"),
}


@dataclass(frozen=True)
class Snack:
    day: date
    time: time
    fruits: tuple[str, ...]
    photo: str


FILLED_WEEK = (
    Snack(date(2026, 11, 30), time(11, 15), ("apple",), "apple.webp"),
    Snack(PREVIEW_DATE, time(16, 20), ("pear",), "snack-pear-photo.webp"),
)
EMPTY_WEEK: tuple[Snack, ...] = ()


def preview_context(*, empty: bool) -> dict[str, object]:
    """Собрать прогресс и коллекцию из тех же записей, что и дневник."""
    snacks = EMPTY_WEEK if empty else FILLED_WEEK
    completed = {snack.day.weekday() for snack in snacks}
    unlocked = {fruit for snack in snacks for fruit in snack.fruits}
    return {
        "preview_date": PREVIEW_DATE.isoformat(),
        "completed_days": len(completed),
        "weekdays": [
            {
                "label": day,
                "completed": index in completed,
                "today": index == PREVIEW_DATE.weekday(),
            }
            for index, day in enumerate(WEEKDAYS)
        ],
        "fruits": [
            {
                "name": name,
                "icon": (
                    f"{FRUIT_ICONS}/"
                    f"{FRUIT_ICON_FILES[fruit][0 if fruit in unlocked else 1]}"
                ),
                "unlocked": fruit in unlocked,
            }
            for fruit, name in FRUITS.items()
        ],
        "today_snacks": [
            {
                "time": snack.time.strftime("%H:%M"),
                "title": ", ".join(FRUITS[fruit] for fruit in snack.fruits),
                "photo": f"detections/images/{snack.photo}",
                "fruits": [
                    {
                        "name": FRUITS[fruit],
                        "icon": f"{FRUIT_ICONS}/{FRUIT_ICON_FILES[fruit][0]}",
                    }
                    for fruit in snack.fruits
                ],
            }
            for snack in snacks
            if snack.day == PREVIEW_DATE
        ],
    }
