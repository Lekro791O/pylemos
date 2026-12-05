"""Проверки источников КБЖУ, валидации массы и общих настроек."""

import json
from decimal import Decimal
from tempfile import TemporaryDirectory
from typing import cast
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from core.models import NutritionMode, SiteSettings
from detections.models import DiaryEntry
from pylemos.models import (
    AnalysisResult,
    Detection,
    ModelNutrition,
)

from .test_diary import analyze_and_save, image_bytes
from .test_exports import download_bytes


class NutritionTests(TestCase):
    def setUp(self) -> None:
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.owner = get_user_model().objects.create_user("owner")
        self.client.force_login(self.owner)
        self.analyze = reverse("detections:analyze")

    def save_snack(
        self, *, result: AnalysisResult | None = None, **data: str
    ) -> DiaryEntry:
        with patch(
            "pylemos.models.analyze_image",
            return_value=result or AnalysisResult("ok"),
        ) as analyze:
            response = analyze_and_save(
                self.client,
                {
                    "photo": SimpleUploadedFile(
                        "snack.png", image_bytes("PNG")
                    ),
                    **data,
                },
            )
        self.assertEqual(response.status_code, 302)
        analyze.assert_called_once()
        return DiaryEntry.objects.latest("pk")

    def preview(self, result: AnalysisResult, **data: str) -> HttpResponse:
        with patch("pylemos.models.analyze_image", return_value=result):
            response = self.client.post(
                self.analyze,
                {
                    "photo": SimpleUploadedFile(
                        "snack.png", image_bytes("PNG")
                    ),
                    **data,
                },
            )
        return cast(HttpResponse, response)

    def test_manual_mixture_preview_save_and_exports(self) -> None:
        result = AnalysisResult(
            "ok",
            (
                Detection("apple", 0.9, (0, 0, 2, 2)),
                Detection("banana", 0.9, (2, 2, 4, 4)),
            ),
        )
        preview = self.preview(result)
        self.assertNotContains(preview, 'name="mass_grams"')
        self.assertContains(preview, 'name="mass_apple"')
        self.assertContains(preview, 'name="mass_banana"')
        self.assertContains(preview, "Масса не определена")
        for payload in (
            {"mass_grams": "230"},
            {"mass_apple": "bad"},
            {"mass_apple": "-1"},
            {"mass_apple": "5001"},
            {"mass_apple": "3000", "mass_banana": "2500"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(
                    self.preview(result, **payload).status_code,
                    400,
                )
        self.assertFalse(DiaryEntry.objects.exists())

        partial = self.preview(result, mass_apple="150")
        self.assertContains(partial, "78,00 ккал")
        self.assertContains(partial, "Неучтённые фрукты — Банан")
        masses = {"mass_apple": "150", "mass_banana": "80"}
        complete = self.preview(result, **masses)
        self.assertContains(complete, "149,20 ккал")
        snack = self.save_snack(result=result, **masses)
        self.assertEqual(snack.mass_grams, Decimal("230"))
        self.assertEqual(snack.mass_source, "manual")
        self.assertEqual(
            snack.fruit_mass_sources, {"apple": "manual", "banana": "manual"}
        )
        self.assertTrue(snack.manual_mass_enabled)
        detail = self.client.get(
            reverse("detections:snack_detail", args=[snack.pk])
        )
        self.assertContains(detail, "Полный итог")
        self.assertContains(detail, "149,20 ккал")
        export = self.client.get(
            reverse("detections:snack_export", args=[snack.pk])
        )
        data = json.loads(download_bytes(export))["entries"][0]
        self.assertEqual(data["mass_source"], "manual")
        self.assertEqual(data["nutrition"]["totals"]["energy_kcal"], 149.2)
        self.assertEqual(
            [fruit["mass_source"] for fruit in data["fruits"]], ["manual"] * 2
        )
        csv = self.client.get(
            reverse("detections:snack_export_csv", args=[snack.pk])
        )
        self.assertIn(
            "Яблоко: ручной ввод; Банан: ручной ввод",
            download_bytes(csv).decode(),
        )

    def test_complete_partial_and_unknown_reference_nutrition(self) -> None:
        settings = SiteSettings.get_solo()
        settings.manual_mass_enabled = False
        settings.save()
        apple = Detection("apple", 0.9, (0, 0, 2, 2), 150)
        banana = Detection("banana", 0.9, (2, 2, 4, 4), 80)
        complete = self.save_snack(
            result=AnalysisResult("ok", (apple, banana))
        )
        self.assertEqual(complete.mass_grams, Decimal("230"))
        self.assertEqual(complete.nutrition.status, "complete")
        self.assertEqual(
            complete.nutrition.totals,
            tuple(map(Decimal, ("149.20", "1.26", "0.52", "38.99"))),
        )

        banana_without_mass = Detection("banana", 0.9, (2, 2, 4, 4))
        partial = self.save_snack(
            result=AnalysisResult("ok", (apple, banana_without_mass))
        )
        self.assertIsNone(partial.mass_grams)
        self.assertEqual(partial.nutrition.status, "partial")
        self.assertEqual(partial.nutrition.not_counted, ["Банан"])
        self.assertEqual(
            partial.nutrition.accounted_mass_grams, Decimal("150")
        )
        self.assertEqual(
            partial.nutrition.totals,
            tuple(map(Decimal, ("78", "0.39", "0.26", "20.72"))),
        )
        detail = self.client.get(
            reverse("detections:snack_detail", args=[partial.pk])
        )
        for text in (
            "Частичный итог за",
            "Неучтённые фрукты — Банан",
            "USDA FoodData Central",
            "food-details/171688/nutrients",
            "78,00 ккал",
        ):
            self.assertContains(detail, text)

        same_fruit_partial = self.save_snack(
            result=AnalysisResult(
                "ok", (apple, Detection("apple", 0.9, (2, 2, 4, 4)))
            )
        )
        self.assertIsNone(same_fruit_partial.mass_grams)
        self.assertEqual(same_fruit_partial.nutrition.status, "partial")
        self.assertEqual(
            same_fruit_partial.nutrition.not_counted, ["Яблоко (часть порции)"]
        )
        self.assertEqual(
            same_fruit_partial.nutrition.totals, partial.nutrition.totals
        )
        detail = self.client.get(
            reverse("detections:snack_detail", args=[same_fruit_partial.pk])
        )
        self.assertContains(
            detail, "Неучтённые фрукты — Яблоко (часть порции)"
        )

        settings.manual_mass_enabled = True
        settings.save()
        snack = self.save_snack(result=AnalysisResult("ok", (apple, banana)))
        self.assertEqual(snack.nutrition.status, "unknown")
        self.assertIsNone(snack.nutrition.totals)
        single = self.save_snack(
            result=AnalysisResult("ok", (apple,)), mass_grams="100"
        )
        self.assertEqual(
            single.nutrition.totals,
            tuple(map(Decimal, ("52", ".26", ".17", "13.81"))),
        )

    def test_mass_bounds(self) -> None:
        for mass, message in (
            ("-1", "не меньше 0,1 г"),
            ("0", "не меньше 0,1 г"),
            ("5000.1", "не больше 5000 г"),
            ("9999999", "не больше 5000 г"),
            ("0.11", "с точностью до 0,1 г"),
            ("слово", "Введите массу числом"),
            ("NaN", "Введите массу числом"),
        ):
            with self.subTest(mass=mass):
                response = self.client.post(
                    self.analyze,
                    {
                        "mass_grams": mass,
                        "photo": SimpleUploadedFile(
                            "snack.png", image_bytes("PNG")
                        ),
                    },
                )
                self.assertContains(response, message, status_code=400)
        self.assertFalse(DiaryEntry.objects.exists())
        self.assertEqual(
            self.save_snack(mass_grams="5000").mass_grams, Decimal("5000")
        )
        self.assertEqual(
            self.save_snack(mass_grams="0.1").mass_grams, Decimal("0.1")
        )

    def test_admin_mode_ignores_manual_values_and_preserves_old_records(
        self,
    ) -> None:
        self.assertNotContains(
            self.client.get(self.analyze), 'name="mass_grams"'
        )
        self.assertContains(
            self.preview(AnalysisResult("ok")), 'name="mass_grams"'
        )
        previous = DiaryEntry.objects.create(
            owner=self.owner,
            title="Старая запись",
            fruits=["apple"],
            mass_grams=Decimal("175"),
        )
        admin = get_user_model().objects.create_superuser("admin")
        self.client.force_login(admin)
        settings_url = reverse("admin:core_sitesettings_change")
        self.assertContains(
            self.client.get(settings_url), "Вводить массу вручную"
        )
        self.assertContains(
            self.client.get(settings_url), "сможет возвращать КБЖУ"
        )
        response = self.client.post(
            settings_url,
            {
                "_save": "1",
                "nutrition_mode": "model",
                "confidence_threshold": "0.25",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SiteSettings.get_solo().manual_mass_enabled)
        self.assertEqual(
            SiteSettings.get_solo().nutrition_mode, NutritionMode.MODEL
        )
        self.assertEqual(SiteSettings.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SiteSettings.objects.bulk_create([SiteSettings(pk=2)])

        self.client.force_login(self.owner)
        form_page = self.client.get(self.analyze)
        self.assertNotContains(form_page, 'name="mass_grams"')
        preview = self.preview(AnalysisResult("ok"))
        self.assertNotContains(preview, 'name="mass_grams"')
        self.assertContains(preview, "Масса не определена")
        automatic = self.save_snack(mass_grams="185", mass_apple="-100")
        self.assertIsNone(automatic.mass_grams)
        self.assertEqual(automatic.fruit_masses, {})
        detail = self.client.get(
            reverse("detections:snack_detail", args=[automatic.pk])
        )
        self.assertContains(detail, "Масса не определена")
        self.assertContains(detail, "Расчёт пока недоступен")
        self.assertNotContains(detail, "0,00 ккал")

        previous.refresh_from_db()
        detail = self.client.get(
            reverse("detections:snack_detail", args=[previous.pk])
        )
        self.assertContains(detail, "Архивный состав")
        self.assertContains(detail, "175")
        self.assertEqual(previous.mass_grams, Decimal("175"))
        self.assertIsNone(previous.nutrition.totals)

    def test_model_nutrition_has_its_own_setting_and_source(self) -> None:
        settings = SiteSettings.get_solo()
        self.assertTrue(settings.manual_mass_enabled)
        self.assertEqual(settings.nutrition_mode, NutritionMode.REFERENCE)
        detection = Detection("apple", 0.9, (0, 0, 2, 2))
        result = AnalysisResult(
            "ok", (detection,), ModelNutrition("complete", 71.5, 1, 2, 3)
        )
        reference = self.save_snack(result=result, mass_grams="100")
        reference_url = reverse("detections:snack_detail", args=[reference.pk])
        self.assertContains(self.client.get(reference_url), "52,00 ккал")

        settings.nutrition_mode = NutritionMode.MODEL
        settings.save()
        self.assertNotContains(
            self.client.get(self.analyze), 'name="mass_grams"'
        )
        self.assertContains(
            self.preview(AnalysisResult("ok")), 'name="mass_grams"'
        )
        self.assertContains(self.client.get(reference_url), "52,00 ккал")
        available = self.save_snack(result=result, mass_grams="100")
        self.assertEqual(available.mass_grams, Decimal("100"))
        detail_url = reverse("detections:snack_detail", args=[available.pk])
        detail = self.client.get(detail_url)
        self.assertContains(detail, "71,5 ккал")
        self.assertContains(detail, "Расчёт моделью")
        self.assertContains(detail, "Источник — Модель распознавания")
        self.assertNotContains(detail, "USDA FoodData Central")
        for missing_result in (
            AnalysisResult("ok"),
            AnalysisResult("ok", (detection,)),
        ):
            with self.subTest(detections=missing_result.detections):
                snack = self.save_snack(
                    result=missing_result, mass_grams="100"
                )
                url = reverse("detections:snack_detail", args=[snack.pk])
                detail = self.client.get(url)
                self.assertContains(detail, "Расчёт пока недоступен")
                self.assertNotContains(detail, "52,00 ккал")
                self.assertIsNone(snack.nutrition.totals)
        export = reverse("detections:snack_export", args=[available.pk])
        nutrition = json.loads(download_bytes(self.client.get(export)))[
            "entries"
        ][0]["nutrition"]
        self.assertEqual(nutrition["method"], "model")
        self.assertEqual(nutrition["source"], "Модель распознавания")
        self.assertEqual(nutrition["totals"]["energy_kcal"], 71.5)

        settings.manual_mass_enabled = False
        settings.save()
        self.assertNotContains(
            self.client.get(self.analyze), 'name="mass_grams"'
        )
        partial = self.save_snack(
            result=AnalysisResult(
                "ok",
                (
                    Detection("apple", 0.9, (0, 0, 2, 2), 65),
                    Detection("banana", 0.9, (2, 2, 4, 4)),
                ),
                ModelNutrition("partial", 40, 1, 0.2, 5, 65, ("banana",)),
            ),
            mass_grams="100",
        )
        self.assertIsNone(partial.mass_grams)
        self.assertEqual(partial.fruit_masses, {"apple": "65.0"})
        detail = self.client.get(
            reverse("detections:snack_detail", args=[partial.pk])
        )
        self.assertContains(detail, "Частичный итог за 65 г")
        self.assertContains(detail, "Неучтённые фрукты — Банан")
        settings.nutrition_mode = NutritionMode.REFERENCE
        settings.save()
        self.assertContains(self.client.get(detail_url), "71,5 ккал")


class NutritionMigrationTests(TransactionTestCase):
    def test_existing_settings_and_legacy_entry_get_reference_mode(
        self,
    ) -> None:
        before = [
            ("core", "0001_initial"),
            (
                "detections",
                "0002_diaryentry_fruits_diaryentry_mass_grams_and_more",
            ),
        ]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(before)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old_apps = executor.loader.project_state(before).apps
        old_apps.get_model("core", "SiteSettings").objects.create(
            pk=1, manual_mass_enabled=False
        )
        owner = get_user_model().objects.create_user("legacy")
        record = old_apps.get_model("detections", "DiaryEntry").objects.create(
            owner_id=owner.pk,
            title="Архив",
            fruits=["apple"],
            mass_grams=Decimal("100"),
        )
        MigrationExecutor(connection).migrate(latest)

        settings = SiteSettings.get_solo()
        self.assertFalse(settings.manual_mass_enabled)
        self.assertEqual(settings.nutrition_mode, NutritionMode.REFERENCE)
        self.assertEqual(SiteSettings.objects.count(), 1)
        snack = DiaryEntry.objects.get(pk=record.pk)
        self.assertEqual(snack.nutrition_mode, NutritionMode.REFERENCE)
        self.assertEqual(snack.mass_grams, Decimal("100"))
        self.assertEqual(snack.fruits, ["apple"])
        self.assertIsNone(snack.nutrition.totals)
