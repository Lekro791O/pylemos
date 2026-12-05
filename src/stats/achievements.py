"""Правила достижений по дням с подтверждёнными перекусами."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from detections.fruits import FRUITS

from .queries import DaySummary, monday

BASKET_TARGET = 25
RETURN_GAP_DAYS = 7


@dataclass(frozen=True)
class Achievement:
    key: str
    icon: str
    title: str
    condition: str
    progress: int
    target: int
    opened: date | None
    reaction: str
    weekly: bool = False
    completed_weeks: tuple[date, ...] = ()
    progress_unit: str = ""


def achievements(days: list[DaySummary], today: date) -> list[Achievement]:
    """Рассчитать даты открытия из оставшихся записей."""
    current_week = monday(today)
    ordered = sorted(days, key=lambda day: day.day)
    first_fruit: dict[str, date] = {}
    seen_by_week: dict[date, set[str]] = defaultdict(set)
    completed: dict[int, dict[date, date]] = {3: {}, 4: {}}
    fruit_total = 0
    basket_opened = None
    return_opened = None
    previous_day = None
    for day in ordered:
        fruit_total += sum(day.counts.values())
        if basket_opened is None and fruit_total >= BASKET_TARGET:
            basket_opened = day.day
        # День прошлого перекуса и день возвращения не входят в перерыв.
        if (
            return_opened is None
            and previous_day is not None
            and (day.day - previous_day).days - 1 >= RETURN_GAP_DAYS
        ):
            return_opened = day.day
        previous_day = day.day
        week = monday(day.day)
        for fruit, count in day.counts.items():
            if count:
                first_fruit.setdefault(fruit, day.day)
                seen_by_week[week].add(fruit)
        for target, weeks in completed.items():
            if len(seen_by_week[week]) >= target:
                weeks.setdefault(week, day.day)

    first_day = ordered[0].day if ordered else None
    cards = [
        Achievement(
            "first",
            "first",
            "Первый перекус",
            "Сохрани перекус с распознанным фруктом.",
            int(first_day is not None),
            1,
            first_day,
            "В дневнике появился первый перекус с распознанным фруктом.",
        ),
        *(
            Achievement(
                fruit,
                f"new-{fruit}",
                f"Новинка: {label.lower()}",
                "Сохрани перекус, в котором впервые распознан этот фрукт.",
                int(fruit in first_fruit),
                1,
                first_fruit.get(fruit),
                f"Новый фрукт в дневнике — {label.lower()}.",
            )
            for fruit, label in FRUITS.items()
        ),
    ]
    for target, key, title, condition, reaction in (
        (
            3,
            "variety",
            "Разнообразная неделя",
            "Распознай три разных вида фруктов с понедельника по воскресенье.",
            "На этой неделе в дневнике появились три разных вида фруктов.",
        ),
        (
            4,
            "collection",
            "Коллекция недели",
            "Собери яблоко, банан, грушу и апельсин за одну неделю.",
            "Коллекция этой недели собрана: яблоко, банан, груша и апельсин.",
        ),
    ):
        weeks = completed[target]
        cards.append(
            Achievement(
                key,
                key,
                title,
                condition,
                min(len(seen_by_week[current_week]), target),
                target,
                min(weeks.values(), default=None),
                reaction,
                weekly=True,
                completed_weeks=tuple(
                    week for week in reversed(weeks) if week < current_week
                ),
            )
        )
    for target in (5, 15, 30):
        cards.append(
            Achievement(
                f"days-{target}",
                f"diary-{target}",
                f"Дневник растёт · {target} дней",
                f"Отметь {target} разных дней перекусами с фруктами.",
                min(len(ordered), target),
                target,
                ordered[target - 1].day if len(ordered) >= target else None,
                f"В дневнике уже {target} разных дней с перекусами.",
            )
        )
    cards.extend(
        (
            Achievement(
                "full-basket",
                "full-basket",
                "Полная корзина",
                "Сохрани перекусы с 25 распознанными фруктами.",
                min(fruit_total, BASKET_TARGET),
                BASKET_TARGET,
                basket_opened,
                "Корзина полна! В дневнике уже 25 распознанных фруктов.",
                progress_unit="фруктов",
            ),
            Achievement(
                "welcome-back",
                "welcome-back",
                "С возвращением",
                "Сохрани перекус с фруктом после семи полных дней перерыва.",
                int(return_opened is not None),
                1,
                return_opened,
                "С возвращением! В дневнике снова появился фруктовый перекус.",
            ),
        )
    )
    return cards
