"""КБЖУ сырой съедобной части фруктов по USDA FoodData Central."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal, NamedTuple

from .fruits import FRUITS

SOURCE_NAME = "USDA FoodData Central · SR Legacy (апрель 2018)"
SOURCE_URL = "https://fdc.nal.usda.gov/download-datasets/"
MODEL_SOURCE = "Модель распознавания"
MIN_MASS = Decimal("0.1")
MAX_MASS = Decimal("5000")


class Nutrients(NamedTuple):
    energy_kcal: Decimal
    protein_g: Decimal
    fat_g: Decimal
    carbohydrates_g: Decimal


@dataclass(frozen=True)
class Reference:
    fdc_id: int
    per_100g: Nutrients

    @property
    def url(self) -> str:
        return f"https://fdc.nal.usda.gov/food-details/{self.fdc_id}/nutrients"


# Яблоки с кожурой, бананы, груши и апельсины всех коммерческих сортов.
REFERENCES = {
    "apple": Reference(
        171688, Nutrients(*map(Decimal, ("52", ".26", ".17", "13.81")))
    ),
    "banana": Reference(
        173944, Nutrients(*map(Decimal, ("89", "1.09", ".33", "22.84")))
    ),
    "pear": Reference(
        169118, Nutrients(*map(Decimal, ("57", ".36", ".14", "15.23")))
    ),
    "orange": Reference(
        169097, Nutrients(*map(Decimal, ("47", ".94", ".12", "11.75")))
    ),
}


@dataclass(frozen=True)
class FruitPortion:
    name: str
    mass_grams: Decimal | None
    reference_url: str | None
    partial_mass: bool = False
    mass_source: str = ""
    mass_source_label: str = ""


@dataclass(frozen=True)
class NutritionSummary:
    status: Literal["unknown", "partial", "complete"]
    fruits: list[FruitPortion]
    accounted_mass_grams: Decimal | None
    totals: Nutrients | None
    model_excluded: list[str] | None = None

    @property
    def not_counted(self) -> list[str]:
        if self.model_excluded is not None:
            return self.model_excluded
        return [
            fruit.name + (" (часть порции)" if fruit.partial_mass else "")
            for fruit in self.fruits
            if (
                fruit.mass_grams is None
                or fruit.reference_url is None
                or fruit.partial_mass
            )
        ]


def summarize_nutrition(
    fruits: list[str],
    total_mass: Decimal | None,
    masses: dict[str, str],
    *,
    partially_weighed_fruits: Sequence[str] = (),
    trusted: bool = True,
    mass_sources: Mapping[str, str] | None = None,
    mass_labels: Mapping[str, str] | None = None,
    snapshot: dict[str, Any] | None = None,
) -> NutritionSummary:
    """Пересчитать КБЖУ по известным массам и округлить только сумму."""
    portions = []
    weighted = []
    accounted_mass = Decimal(0)
    for fruit in dict.fromkeys(fruits):
        reference = REFERENCES.get(fruit) if trusted else None
        mass = Decimal(masses[fruit]) if fruit in masses else None
        if mass is None and len(fruits) == 1:
            mass = total_mass  # Общая масса относится к единственному виду.
        if mass is not None and mass <= 0:
            mass = None
        source = (
            (mass_sources or {}).get(fruit, "") if mass is not None else ""
        )
        portions.append(
            FruitPortion(
                FRUITS.get(fruit, fruit),
                mass,
                reference.url if reference else None,
                partial_mass=fruit in partially_weighed_fruits,
                mass_source=source,
                mass_source_label=(mass_labels or {}).get(source, ""),
            )
        )
        if snapshot is None and mass is not None and reference is not None:
            weighted.append(
                [value * mass / 100 for value in reference.per_100g]
            )
            accounted_mass += mass
    if snapshot is not None:
        stored_totals = snapshot["totals"]
        stored_mass = snapshot["accounted_mass_grams"]
        return NutritionSummary(
            snapshot["status"],
            portions,
            Decimal(stored_mass) if stored_mass is not None else None,
            Nutrients(*map(Decimal, stored_totals)) if stored_totals else None,
            snapshot["not_counted"],
        )
    if not weighted:
        return NutritionSummary("unknown", portions, None, None)

    totals = Nutrients(
        *(
            sum(values, Decimal(0)).quantize(Decimal("0.01"), ROUND_HALF_UP)
            for values in zip(*weighted, strict=True)
        )
    )
    return NutritionSummary(
        "complete"
        if len(weighted) == len(portions) and not partially_weighed_fruits
        else "partial",
        portions,
        accounted_mass,
        totals,
    )


def snapshot_nutrition(summary: NutritionSummary) -> dict[str, Any]:
    """Зафиксировать итог и охват с точностью исходных Decimal."""
    mass = summary.accounted_mass_grams
    return {
        "status": summary.status,
        "accounted_mass_grams": str(mass) if mass is not None else None,
        "totals": list(map(str, summary.totals)) if summary.totals else None,
        "not_counted": summary.not_counted,
    }


def summarize_model_nutrition(
    portions: list[FruitPortion], data: dict[str, Any]
) -> NutritionSummary:
    """Показать переданные моделью числа и заявленный ею охват."""
    if not data:
        return NutritionSummary("unknown", portions, None, None, [])
    mass = data.get("accounted_mass_grams")
    return NutritionSummary(
        data["coverage"],
        portions,
        Decimal(str(mass)) if mass is not None else None,
        Nutrients(*(Decimal(str(data[field])) for field in Nutrients._fields)),
        [FRUITS.get(fruit, fruit) for fruit in data["unaccounted_fruits"]],
    )
