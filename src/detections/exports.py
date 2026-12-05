"""Представление личных записей в JSON и CSV."""

import csv
import json
from collections.abc import Iterable, Iterator
from datetime import tzinfo
from decimal import Decimal
from typing import TypedDict

from django.http import HttpRequest, StreamingHttpResponse
from django.urls import reverse
from django.utils import timezone

from core.models import NutritionMode

from .models import DiaryEntry, MassSource
from .nutrition import SOURCE_NAME, SOURCE_URL, NutritionSummary


class ExportFruit(TypedDict):
    name: str
    mass_grams: float | None
    mass_source: str | None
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
    mass_source: str | None
    manual_mass_enabled: bool | None
    fruits: list[ExportFruit]
    nutrition: ExportNutrition


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _export_entry(
    request: HttpRequest,
    entry: DiaryEntry,
    zone: tzinfo,
) -> ExportEntry:
    recorded_at = timezone.localtime(entry.recorded_at, zone)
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
        "mass_source": entry.overall_mass_source or None,
        "manual_mass_enabled": entry.manual_mass_enabled,
        "fruits": export_fruits(nutrition),
        "nutrition": export_nutrition(entry, nutrition),
    }


def export_fruits(nutrition: NutritionSummary) -> list[ExportFruit]:
    return [
        {
            "name": fruit.name,
            "mass_grams": _number(fruit.mass_grams),
            "partial_mass": fruit.partial_mass,
            "mass_source": fruit.mass_source or None,
            "reference_url": fruit.reference_url,
        }
        for fruit in nutrition.fruits
    ]


def export_nutrition(
    entry: DiaryEntry, nutrition: NutritionSummary
) -> ExportNutrition:
    return {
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
    }


def export_diary(
    request: HttpRequest, entries: Iterable[DiaryEntry], export_format: str
) -> StreamingHttpResponse:
    """Сформировать выгрузку из уже проверенной выборки владельца."""
    zone = timezone.get_current_timezone()
    data = (_export_entry(request, entry, zone) for entry in entries)
    if export_format == "csv":
        response = StreamingHttpResponse(
            _csv_rows(data), content_type="text/csv; charset=utf-8"
        )
    else:
        response = StreamingHttpResponse(
            _json_chunks(data), content_type="application/json"
        )
    response["Content-Disposition"] = (
        f'attachment; filename="pylemos-diary.{export_format}"'
    )
    return response


def _json_chunks(entries: Iterable[ExportEntry]) -> Iterator[str]:
    yield '{"schema_version":1,"entries":['
    separator = ""
    has_reference = False
    for entry in entries:
        yield separator + json.dumps(entry, ensure_ascii=False)
        separator = ","
        has_reference |= (
            entry["nutrition"]["method"] == NutritionMode.REFERENCE
        )
    reference = (
        {
            "name": SOURCE_NAME,
            "url": SOURCE_URL,
            "basis": "100 г съедобной части сырых фруктов",
        }
        if has_reference
        else None
    )
    yield (
        '],"nutrition_reference":'
        + json.dumps(reference, ensure_ascii=False)
        + "}"
    )


def _spreadsheet_text(value: str) -> str:
    """Сохранить произвольное название как текст в табличном редакторе."""
    return (
        "'" + value
        if value.lstrip().startswith(("=", "+", "-", "@"))
        else value
    )


class CSVRow:
    def write(self, row: str) -> str:
        return row


def _csv_rows(entries: Iterable[ExportEntry]) -> Iterator[str]:
    yield "\ufeff"
    writer = csv.writer(CSVRow())
    yield writer.writerow(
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
            "Источник общей массы",
            "Источники массы по видам",
            "Ручной ввод массы включён",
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
        yield writer.writerow(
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
                MassSource(entry["mass_source"]).label
                if entry["mass_source"]
                else None,
                _spreadsheet_text(
                    "; ".join(
                        f"{fruit['name']}: {MassSource(source).label}"
                        for fruit in fruits
                        if (source := fruit["mass_source"])
                    )
                ),
                {True: "Да", False: "Нет"}.get(entry["manual_mass_enabled"])
                if entry["manual_mass_enabled"] is not None
                else None,
            ]
        )
