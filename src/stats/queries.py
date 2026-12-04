"""Агрегация подтверждённых детекций по дням и классам."""

from dataclasses import dataclass
from datetime import date, timedelta

from django.contrib.auth.models import AbstractBaseUser
from django.db.models import Count, IntegerField, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast

from detections.fruits import FRUITS
from detections.models import DiaryEntry


@dataclass(frozen=True)
class DaySummary:
    day: date
    snacks: int
    counts: dict[str, int]


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def confirmed_days(
    owner: AbstractBaseUser,
    *,
    start: date | None = None,
    end: date | None = None,
    exclude: DiaryEntry | None = None,
) -> list[DaySummary]:
    """Вернуть по строке на локальный день, не загружая фото и детекции."""
    analysis = DiaryEntry._meta.get_field("analysis_result").name
    pk = DiaryEntry._meta.pk.name
    entries = DiaryEntry.objects.for_owner(owner).confirmed().with_local_day()
    if start is not None:
        entries = entries.filter(local_day__gte=start)
    if end is not None:
        entries = entries.filter(local_day__lte=end)
    if exclude is not None:
        entries = entries.exclude(**{pk: exclude.pk})
    counts = {
        fruit: Sum(
            Cast(
                KeyTextTransform.from_lookup(
                    f"{analysis}__confirmed_counts__{fruit}"
                ),
                IntegerField(),
            ),
            default=0,
        )
        for fruit in FRUITS
    }
    rows = (
        entries.values("local_day")
        .annotate(snacks=Count(pk), **counts)
        .order_by("local_day")
    )
    return [
        DaySummary(
            row["local_day"],
            row["snacks"],
            {fruit: row[fruit] for fruit in FRUITS},
        )
        for row in rows
    ]


def fruit_types(days: list[DaySummary]) -> set[str]:
    return {
        fruit for day in days for fruit, count in day.counts.items() if count
    }
