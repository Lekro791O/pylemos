"""Поддерживаемые фрукты и их локальные значки для дневника."""

FRUITS = {
    "apple": "Яблоко",
    "banana": "Банан",
    "pear": "Груша",
    "orange": "Апельсин",
}


def fruit_icon(fruit: str, *, unlocked: bool) -> str:
    """Выбрать цветную или монохромную версию значка."""
    suffix = "" if unlocked else "-gray"
    return f"detections/images/fruits/{fruit}{suffix}.svg"


def fruit_icons(fruits: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    return [
        {"name": FRUITS[fruit], "icon": fruit_icon(fruit, unlocked=True)}
        for fruit in fruits
        if fruit in FRUITS
    ]
