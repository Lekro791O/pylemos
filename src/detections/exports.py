"""Представление личных записей в JSON и CSV."""

import csv
from collections.abc import Iterable
from decimal import Decimal
from typing import TypedDict

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone

from core.models import NutritionMode

from .models import DiaryEntry
from .nutrition import SOURCE_NAME, SOURCE_URL


class ExportFruit(TypedDict):
    name: str
    mass_grams: float | None
    partial_mass: bool
    reference_url: str | None


class ExportNutrition(TypedDict):
    status: str
    is_partial: bool
    method: str
    source: str | None
    source_url: str | None
    accounted_mass_grams: float | None
    not_counted: list[str]
    totals: dict[str, float] | None


class ExportEntry(TypedDict):
    date: str
    time: str
    title: str
    composition_source: str
    composition_status: str
    photo_url: str | None
    mass_grams: float | None
    fruits: list[ExportFruit]
    nutrition: ExportNutrition


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _export_entry(request: HttpRequest, entry: DiaryEntry) -> ExportEntry:
    recorded_at = timezone.localtime(entry.recorded_at)
    date, time = recorded_at.isoformat(timespec="seconds").split("T", 1)
    nutrition = entry.nutrition
    photo_url = None
    if entry.photo:
        photo_url = request.build_absolute_uri(
            reverse("detections:snack_photo", args=[entry.pk])
        )
    return {
        "date": date,
        "time": time,
        "title": entry.title,
        "composition_source": entry.composition_source,
        "composition_status": entry.composition_label,
        "photo_url": photo_url,
        "mass_grams": _number(entry.mass_grams),
        "fruits": [
            {
                "name": fruit.name,
                "mass_grams": _number(fruit.mass_grams),
                "partial_mass": fruit.partial_mass,
                "reference_url": fruit.reference_url,
            }
            for fruit in nutrition.fruits
        ],
        "nutrition": {
            "status": nutrition.status,
            "is_partial": nutrition.status == "partial",
            "method": entry.nutrition_mode,
            "source": entry.nutrition_source
            if nutrition.totals is not None
            else None,
            "source_url": entry.nutrition_source_url
            if nutrition.totals is not None
            else None,
            "accounted_mass_grams": _number(nutrition.accounted_mass_grams),
            "not_counted": nutrition.not_counted,
            "totals": (
                {
                    key: float(value)
                    for key, value in nutrition.totals._asdict().items()
                }
                if nutrition.totals is not None
                else None
            ),
        },
    }


def export_diary(
    request: HttpRequest, entries: Iterable[DiaryEntry], export_format: str
) -> HttpResponse:
    """Сформировать выгрузку из уже проверенной выборки владельца."""
    data = (_export_entry(request, entry) for entry in entries)
    if export_format == "csv":
        return _csv_response(data)
    records = list(data)
    response = JsonResponse(
        {
            "schema_version": 1,
            "nutrition_reference": {
                "name": SOURCE_NAME,
                "url": SOURCE_URL,
                "basis": "100 г съедобной части сырых фруктов",
            }
            if any(
                record["nutrition"]["method"] == NutritionMode.REFERENCE
                for record in records
            )
            else None,
            "entries": records,
        },
        json_dumps_params={"ensure_ascii": False, "indent": 2},
    )
    response["Content-Disposition"] = (
        'attachment; filename="pylemos-diary.json"'
    )
    return response


def _spreadsheet_text(value: str) -> str:
    """Сохранить произвольное название как текст в табличном редакторе."""
    return (
        "'" + value
        if value.lstrip().startswith(("=", "+", "-", "@"))
        else value
    )


def _csv_response(entries: Iterable[ExportEntry]) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        'attachment; filename="pylemos-diary.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(
        [
            "Дата",
            "Время",
            "Название",
            "Состав",
            "Происхождение состава",
            "Общая масса, г",
            "Масса по видам, г",
            "Способ получения КБЖУ",
            "КБЖУ: полнота",
            "Учтённая масса, г",
            "Калории, ккал",
            "Белки, г",
            "Жиры, г",
            "Углеводы, г",
            "Неучтённые фрукты",
            "Источник КБЖУ",
            "Фото",
            "Частичный итог",
            "Название источника КБЖУ",
        ]
    )
    labels = {
        "complete": "Полный",
        "partial": "Частичный",
        "unknown": "Неизвестны",
    }
    for entry in entries:
        nutrition = entry["nutrition"]
        totals = nutrition["totals"] or {}
        fruits = entry["fruits"]
        writer.writerow(
            [
                entry["date"],
                entry["time"],
                _spreadsheet_text(entry["title"]),
                _spreadsheet_text(
                    ", ".join(fruit["name"] for fruit in fruits)
                ),
                entry["composition_status"],
                entry["mass_grams"],
                _spreadsheet_text(
                    "; ".join(
                        f"{fruit['name']}: {fruit['mass_grams']:g}"
                        + (" (часть)" if fruit["partial_mass"] else "")
                        for fruit in fruits
                        if fruit["mass_grams"] is not None
                    )
                ),
                NutritionMode(nutrition["method"]).label,
                labels[nutrition["status"]],
                nutrition["accounted_mass_grams"],
                totals.get("energy_kcal"),
                totals.get("protein_g"),
                totals.get("fat_g"),
                totals.get("carbohydrates_g"),
                _spreadsheet_text(", ".join(nutrition["not_counted"])),
                nutrition["source_url"] or nutrition["source"],
                entry["photo_url"],
                "Да" if nutrition["is_partial"] else "Нет",
                nutrition["source"],
            ]
        )
    return response
