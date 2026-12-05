"""Проверки JSON, CSV и изоляции записей владельцев."""

import csv
import json
from collections.abc import Iterator
from typing import cast
from datetime import datetime, timezone as utc_timezone
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.http import StreamingHttpResponse
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from detections.models import CompositionSource, DiaryEntry


def download_bytes(response: object) -> bytes:
    assert isinstance(response, StreamingHttpResponse)
    return b"".join(cast(Iterator[bytes], response.streaming_content))


class ExportTests(TestCase):
    def setUp(self) -> None:
        users = get_user_model()
        owner = users.objects.create_user("owner")
        neighbour = users.objects.create_user("neighbour")
        self.client.force_login(owner)
        self.export = reverse("detections:diary_export")
        self.own = DiaryEntry.objects.create(
            owner=owner,
            title="Первый",
            photo="snacks/example.png",
            fruits=["apple"],
            composition_source=CompositionSource.MODEL,
            mass_grams=Decimal("125"),
            recorded_at=datetime(2026, 12, 3, 23, 55, tzinfo=utc_timezone.utc),
        )
        self.other_own = DiaryEntry.objects.create(
            owner=owner,
            title="Второй",
            fruits=["pear", "apple"],
            composition_source=CompositionSource.MODEL,
            fruit_masses={"pear": "100"},
        )
        self.foreign = DiaryEntry.objects.create(
            owner=neighbour, title="Чужой"
        )

    def test_single_selection_and_entire_diary(self) -> None:
        detail_export = reverse("detections:snack_export", args=[self.own.pk])
        with timezone.override("Europe/Moscow"):
            single = self.client.get(detail_export)
        self.assertEqual(single.status_code, 200)
        self.assertIn(
            'filename="pylemos-diary.json"', single["Content-Disposition"]
        )
        self.assertIn("private", single["Cache-Control"])
        payload = json.loads(download_bytes(single))
        self.assertIn(
            "USDA FoodData Central", payload["nutrition_reference"]["name"]
        )
        self.assertEqual(len(payload["entries"]), 1)
        entry = payload["entries"][0]
        self.assertEqual(entry["date"], "2026-12-04")
        self.assertEqual(entry["time"], "02:55:00+03:00")
        self.assertEqual(entry["mass_grams"], 125)
        self.assertEqual(entry["fruits"][0]["name"], "Яблоко")
        self.assertEqual(entry["fruits"][0]["mass_grams"], 125)
        self.assertEqual(entry["nutrition"]["totals"]["energy_kcal"], 65)
        self.assertEqual(entry["nutrition"]["method"], "reference")
        self.assertEqual(
            entry["nutrition"]["source"],
            payload["nutrition_reference"]["name"],
        )
        self.assertEqual(
            entry["nutrition"]["source_url"],
            payload["nutrition_reference"]["url"],
        )
        self.assertEqual(entry["nutrition"]["status"], "complete")
        self.assertFalse(entry["nutrition"]["is_partial"])
        photo = reverse("detections:snack_photo", args=[self.own.pk])
        self.assertEqual(entry["photo_url"], f"http://testserver{photo}")

        selection = self.client.post(
            self.export, {"ids": [self.other_own.pk, self.other_own.pk]}
        )
        entries = json.loads(download_bytes(selection))["entries"]
        self.assertEqual([entry["title"] for entry in entries], ["Второй"])
        entry = entries[0]
        self.assertIsNone(entry["mass_grams"])
        self.assertIsNone(entry["photo_url"])
        self.assertEqual(entry["nutrition"]["status"], "partial")
        self.assertTrue(entry["nutrition"]["is_partial"])
        self.assertEqual(entry["nutrition"]["not_counted"], ["Яблоко"])
        self.assertEqual(entry["nutrition"]["totals"]["energy_kcal"], 57)

        all_entries = json.loads(download_bytes(self.client.get(self.export)))[
            "entries"
        ]
        self.assertCountEqual(
            [entry["title"] for entry in all_entries], ["Первый", "Второй"]
        )

    def test_reject_foreign_and_malformed_requests(self) -> None:
        foreign_export = reverse(
            "detections:snack_export", args=[self.foreign.pk]
        )
        self.assertEqual(self.client.get(foreign_export).status_code, 404)
        for ids, status in (
            ([self.foreign.pk], 404),
            ([self.own.pk, self.foreign.pk], 404),
            ([self.own.pk, 99999], 404),
            ([self.own.pk, 2**63], 404),
            ([], 400),
            (["none"], 400),
        ):
            with self.subTest(ids=ids):
                result = self.client.post(self.export, {"ids": ids})
                self.assertEqual(result.status_code, status)
                self.assertNotContains(result, "Первый", status_code=status)
                self.assertNotContains(result, "Чужой", status_code=status)

        self.assertEqual(
            self.client.get(self.export, {"ids": self.foreign.pk}).status_code,
            400,
        )
        self.client.logout()
        self.assertEqual(self.client.get(self.export).status_code, 302)
        self.assertEqual(self.client.get(foreign_export).status_code, 302)

    def test_selected_and_entire_exports_from_filtered_second_page(
        self,
    ) -> None:
        day = self.own.recorded_at
        entries = DiaryEntry.objects.bulk_create(
            DiaryEntry(
                owner=self.own.owner,
                title=f"Перекус {index}",
                recorded_at=day,
            )
            for index in range(22)
        )
        self.other_own.recorded_at = day.replace(day=1)
        self.other_own.save(update_fields=["recorded_at"])
        page = self.client.get(
            reverse("detections:history"),
            {"date": self.own.day.isoformat(), "page": "2"},
        )
        self.assertEqual(
            list(page.context["snacks"]),
            [entries[1], entries[0], self.own],
        )
        selected = [entries[1], self.own]
        for export_format, url in (
            ("json", self.export),
            ("csv", reverse("detections:diary_export_csv")),
        ):
            with self.subTest(export_format=export_format):
                ids = [entry.pk for entry in selected]
                result = self.client.post(url, {"ids": ids})
                entire = self.client.get(url)
                for response, expected in (
                    (result, selected),
                    (entire, [*reversed(entries), self.own, self.other_own]),
                ):
                    self.assertEqual(response.status_code, 200)
                    if export_format == "csv":
                        rows = csv.DictReader(
                            StringIO(
                                download_bytes(response).decode("utf-8-sig")
                            )
                        )
                        titles = [row["Название"] for row in rows]
                    else:
                        titles = [
                            row["title"]
                            for row in json.loads(download_bytes(response))[
                                "entries"
                            ]
                        ]
                    self.assertEqual(
                        titles, [entry.title for entry in expected]
                    )
                ids.append(self.foreign.pk)
                self.assertEqual(
                    self.client.post(url, {"ids": ids}).status_code, 404
                )

    def test_csv_single_selection_and_entire_diary(self) -> None:
        single_url = reverse("detections:snack_export_csv", args=[self.own.pk])
        csv_url = reverse("detections:diary_export_csv")
        for response, titles in (
            (self.client.get(single_url), ["Первый"]),
            (
                self.client.post(csv_url, {"ids": [self.other_own.pk]}),
                ["Второй"],
            ),
            (self.client.get(csv_url), ["Первый", "Второй"]),
        ):
            with self.subTest(titles=titles):
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    "pylemos-diary.csv", response["Content-Disposition"]
                )
                content = download_bytes(response)
                self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
                rows = list(
                    csv.DictReader(StringIO(content.decode("utf-8-sig")))
                )
                self.assertCountEqual(
                    [row["Название"] for row in rows], titles
                )
                for row in rows:
                    if row["Название"] == "Первый":
                        self.assertEqual(row["Дата"], "2026-12-03")
                        self.assertEqual(row["Время"], "23:55:00+00:00")
                        self.assertEqual(row["Состав"], "Яблоко")
                        self.assertEqual(row["Калории, ккал"], "65.0")
                        self.assertEqual(row["КБЖУ: полнота"], "Полный")
                        self.assertEqual(row["Частичный итог"], "Нет")
                    else:
                        self.assertEqual(row["Состав"], "Груша, Яблоко")
                        self.assertEqual(row["Общая масса, г"], "")
                        self.assertEqual(row["Фото"], "")
                        self.assertEqual(row["КБЖУ: полнота"], "Частичный")
                        self.assertEqual(row["Частичный итог"], "Да")
                    self.assertEqual(
                        row["Способ получения КБЖУ"], "Справочный расчёт"
                    )
                    self.assertIn(
                        "USDA FoodData Central",
                        row["Название источника КБЖУ"],
                    )
                    self.assertTrue(
                        row["Источник КБЖУ"].startswith(
                            "https://fdc.nal.usda.gov/"
                        )
                    )
        foreign_url = reverse(
            "detections:snack_export_csv", args=[self.foreign.pk]
        )
        self.assertEqual(self.client.get(foreign_url).status_code, 404)
        self.assertEqual(
            self.client.post(
                csv_url, {"ids": [self.own.pk, self.foreign.pk]}
            ).status_code,
            404,
        )
        self.assertContains(
            self.client.post(csv_url),
            "Выберите хотя бы одну запись",
            status_code=400,
        )

    def test_mixed_modes_and_unavailable_model_nutrition(self) -> None:
        owner = self.own.owner
        DiaryEntry.objects.create(
            owner=owner, title="Без оценки", nutrition_mode="model"
        )
        DiaryEntry.objects.create(
            owner=owner,
            title="Оценка модели",
            nutrition_mode="model",
            model_nutrition={
                "coverage": "complete",
                "energy_kcal": 71.5,
                "protein_g": 1,
                "fat_g": 2,
                "carbohydrates_g": 3,
                "unaccounted_fruits": [],
            },
        )
        payload = json.loads(download_bytes(self.client.get(self.export)))
        self.assertIsNotNone(payload["nutrition_reference"])
        entries = {
            entry["title"]: entry["nutrition"] for entry in payload["entries"]
        }
        self.assertEqual(entries["Первый"]["method"], "reference")
        unknown = entries["Без оценки"]
        self.assertEqual(unknown["method"], "model")
        self.assertEqual(unknown["status"], "unknown")
        self.assertIsNone(unknown["totals"])
        self.assertIsNone(unknown["source"])
        self.assertFalse(unknown["is_partial"])
        available = entries["Оценка модели"]
        self.assertEqual(available["method"], "model")
        self.assertEqual(available["source"], "Модель распознавания")
        self.assertIsNone(available["source_url"])

        csv_export = self.client.get(reverse("detections:diary_export_csv"))
        rows = {
            row["Название"]: row
            for row in csv.DictReader(
                StringIO(download_bytes(csv_export).decode("utf-8-sig"))
            )
        }
        unknown_csv = rows["Без оценки"]
        self.assertEqual(
            unknown_csv["Способ получения КБЖУ"], "Расчёт моделью"
        )
        self.assertEqual(unknown_csv["КБЖУ: полнота"], "Неизвестны")
        self.assertEqual(unknown_csv["Калории, ккал"], "")
        self.assertEqual(unknown_csv["Источник КБЖУ"], "")
        self.assertEqual(unknown_csv["Частичный итог"], "Нет")
        available_csv = rows["Оценка модели"]
        self.assertEqual(available_csv["Калории, ккал"], "71.5")
        self.assertEqual(
            available_csv["Название источника КБЖУ"], "Модель распознавания"
        )
