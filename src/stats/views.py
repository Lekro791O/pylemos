"""Страница личной статистики и галерея достижений."""

from datetime import date
from typing import cast

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import AbstractBaseUser
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from detections.fruits import FRUITS, fruit_icon

from .achievements import achievements
from .calendar import MONTHS, WEEKDAYS, calendar_days
from .queries import confirmed_days


@login_required
@never_cache
@require_safe
def overview(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate(timezone=timezone.get_default_timezone())
    raw_year = request.GET.get("year", "")
    year = today.year
    if 1 <= len(raw_year) <= 4 and raw_year.isascii() and raw_year.isdecimal():
        year = int(raw_year) or today.year
    days = confirmed_days(cast(AbstractBaseUser, request.user))
    year_days = [item for item in days if item.day.year == year]
    cells = calendar_days(year, year_days)
    counts = {
        fruit: sum(item.counts[fruit] for item in year_days)
        for fruit in FRUITS
    }
    return render(
        request,
        "stats/overview.html",
        {
            "today": today,
            "year": year,
            "previous_year": year - 1 if year > date.min.year else None,
            "next_year": year + 1 if year < date.max.year else None,
            "cells": cells,
            "weeks": cells[-1].week_column - 1,
            "months": [
                (MONTHS[cell.day.month - 1], cell.week_column)
                for cell in cells
                if cell.day.day == 1
            ],
            "weekdays": WEEKDAYS,
            "year_days": year_days,
            "fruit_total": sum(counts.values()),
            "type_total": sum(count > 0 for count in counts.values()),
            "fruits": [
                (
                    label,
                    counts[fruit],
                    fruit_icon(fruit, unlocked=counts[fruit] > 0),
                )
                for fruit, label in FRUITS.items()
            ],
            "achievements": achievements(days, today),
        },
    )
