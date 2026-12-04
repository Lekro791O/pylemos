"""Личный календарь, правила достижений и порог распознавания."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import SiteSettings
from detections.fruits import FRUITS
from detections.models import CompositionSource, DiaryEntry
from pylemos.models import AnalysisResult, Detection
from stats.achievements import Achievement, achievements
from stats.models import AchievementNotice
from stats.queries import DaySummary

from .test_diary import image_bytes


class StatsTests(TestCase):
    def setUp(self) -> None:
        self.owner = get_user_model().objects.create_user(username="fruit")
        self.overview = reverse("stats:overview")
        self.client.force_login(self.owner)

    def saved(
        self,
        when: datetime,
        counts: dict[str, int],
        *,
        source: str = CompositionSource.MODEL,
        status: str = "ok",
    ) -> DiaryEntry:
        return DiaryEntry.objects.create(
            owner=self.owner,
            title=f"Запись {when.isoformat()}",
            recorded_at=when,
            composition_source=source,
            fruits=["orange"],
            analysis_result={"status": status, "confirmed_counts": counts},
        )

    @override_settings(TIME_ZONE="Europe/Moscow")
    def test_calendar_leap_year_local_dates_and_account_isolation(
        self,
    ) -> None:
        self.client.logout()
        self.assertRedirects(
            self.client.get(self.overview), "/accounts/login/?next=/stats/"
        )
        self.client.force_login(self.owner)
        empty = self.client.get(self.overview, {"year": "2024"})
        self.assertContains(empty, "перекусов пока нет")
        self.assertEqual(len(empty.context["cells"]), 366)
        self.assertEqual(empty.context["cells"][-1].day, date(2024, 12, 31))
        self.assertEqual(
            len(
                self.client.get(self.overview, {"year": "2023"}).context[
                    "cells"
                ]
            ),
            365,
        )

        timestamp = datetime(2024, 2, 28, 22, tzinfo=timezone.utc)
        valid = self.saved(timestamp, {"apple": 2})
        self.saved(timestamp + timedelta(hours=1), {"banana": 1})
        self.saved(timestamp, {"orange": 1}, status="unavailable")
        self.saved(timestamp, {"pear": 1}, source=CompositionSource.LEGACY)
        self.saved(timestamp, {})
        end_of_year = datetime(2024, 12, 31, 22, tzinfo=timezone.utc)
        self.saved(end_of_year, {"pear": 1})

        for year, day, snacks, total in (
            (2024, date(2024, 2, 29), 2, 3),
            (2025, date(2025, 1, 1), 1, 1),
        ):
            with self.subTest(year=year):
                response = self.client.get(self.overview, {"year": year})
                self.assertEqual(response.context["fruit_total"], total)
                self.assertEqual(len(response.context["year_days"]), 1)
                cell = next(
                    item
                    for item in response.context["cells"]
                    if item.day == day
                )
                self.assertEqual(cell.snacks, snacks)
                self.assertIn("private", response.headers["Cache-Control"])

        journal = reverse("detections:history")
        day_filter = {"date": "2024-02-29", "preview": "empty"}
        response = self.client.get(journal, day_filter)
        self.assertIn(valid, response.context["snacks"])
        self.assertFalse(response.context["demo"])
        self.assertEqual(
            self.client.get(journal, {"date": "2023-02-29"}).status_code, 400
        )

        other = get_user_model().objects.create_user(username="other")
        self.client.force_login(other)
        self.assertContains(
            self.client.get(self.overview, {"year": 2024}),
            "перекусов пока нет",
        )
        self.assertFalse(
            self.client.get(journal, day_filter).context["snacks"]
        )
        detail = reverse("detections:snack_detail", args=[valid.pk])
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_weekly_rules_across_new_year_and_cumulative_days(self) -> None:
        monday = date(2024, 12, 30)
        days: list[DaySummary] = []
        cards: dict[str, Achievement] = {}
        for index, fruit in enumerate(FRUITS):
            day = monday + timedelta(days=index)
            days.append(DaySummary(day, 1, {fruit: 1}))
            cards = {card.key: card for card in achievements(days, day)}
            with self.subTest(fruit=fruit):
                self.assertEqual(cards[fruit].opened, day)
                self.assertEqual(cards["collection"].progress, index + 1)
                self.assertEqual(
                    cards["collection"].opened is not None, index == 3
                )
                self.assertEqual(
                    cards["variety"].opened is not None, index >= 2
                )

        next_monday = monday + timedelta(days=7)
        days.append(
            DaySummary(next_monday + timedelta(days=2), 3, {"pear": 1})
        )
        cards = {
            card.key: card
            for card in achievements(days, next_monday + timedelta(days=4))
        }
        self.assertEqual(cards["collection"].progress, 1)
        self.assertEqual(cards["collection"].completed_weeks, (monday,))
        self.assertEqual(cards["variety"].completed_weeks, (monday,))
        self.assertEqual(cards["days-5"].opened, days[-1].day)
        self.assertEqual(cards["days-15"].progress, 5)
        self.assertIsNone(cards["days-30"].opened)

    def test_saved_threshold_and_one_time_reactions(self) -> None:
        today = date(2026, 12, 4)
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        site_settings = SiteSettings.get_solo()
        site_settings.confidence_threshold = 0.6
        site_settings.save()
        weights = "sha256:" + "a" * 64
        result = AnalysisResult(
            "ok",
            tuple(
                Detection(fruit, confidence, (0, 0, 2, 2))
                for fruit, confidence in (
                    ("apple", 0.6),
                    ("banana", 0.9),
                    ("pear", 0.95),
                    ("orange", 0.59),
                    ("other", 0.99),
                )
            ),
            weights_version=weights,
        )
        with (
            TemporaryDirectory() as media,
            self.settings(MEDIA_ROOT=Path(media)),
            patch("django.utils.timezone.localdate", return_value=today),
            patch.object(
                DiaryEntry._meta.get_field("recorded_at"),
                "get_default",
                return_value=now,
            ),
            patch("pylemos.models.analyze_image", return_value=result) as run,
        ):

            def submit() -> DiaryEntry:
                response = self.client.post(
                    reverse("detections:analyze"),
                    {
                        "intent": "save",
                        "fruits": ["orange"],
                        "photo": SimpleUploadedFile(
                            "snack.png", image_bytes("PNG")
                        ),
                    },
                )
                self.assertEqual(response.status_code, 302)
                return DiaryEntry.objects.latest("pk")

            first = submit()
            snapshot = first.analysis_result
            self.assertEqual(run.call_args.kwargs["confidence_threshold"], 0.6)
            self.assertEqual(snapshot["confidence_threshold"], 0.6)
            self.assertEqual(snapshot["weights_version"], weights)
            self.assertEqual(
                snapshot["confirmed_counts"],
                {"apple": 1, "banana": 1, "pear": 1},
            )
            detail = reverse("detections:snack_detail", args=[first.pk])
            self.client.head(detail)
            self.assertContains(self.client.get(detail), "первый перекус")
            self.assertNotContains(self.client.get(detail), "первый перекус")

            site_settings.confidence_threshold = 0.5
            site_settings.save()
            stats = self.client.get(self.overview)
            self.assertEqual(stats.context["fruit_total"], 3)
            self.assertEqual(stats.context["achievements"][6].progress, 3)
            second = submit()
            second_detail = reverse(
                "detections:snack_detail", args=[second.pk]
            )
            self.assertContains(
                self.client.get(second_detail), "недели собрана"
            )
            self.assertNotContains(
                self.client.get(second_detail), "недели собрана"
            )

            home = self.client.get(reverse("detections:today"))
            self.assertTrue(
                all(fruit["unlocked"] for fruit in home.context["fruits"])
            )
            self.assertEqual(home.context["completed_days"], 1)
            old_notices = AchievementNotice.objects.count()
            self.client.get(self.overview)
            self.client.get(self.overview)
            self.assertEqual(AchievementNotice.objects.count(), old_notices)

            delete = reverse("detections:snack_delete", args=[second.pk])
            self.assertEqual(self.client.post(delete).status_code, 302)
            stats = self.client.get(self.overview)
            self.assertEqual(stats.context["fruit_total"], 3)
            self.assertEqual(stats.context["achievements"][6].progress, 3)
            self.assertFalse(
                self.client.get(reverse("detections:today")).context["fruits"][
                    -1
                ]["unlocked"]
            )
            third = submit()
            third_detail = reverse("detections:snack_detail", args=[third.pk])
            self.assertNotContains(
                self.client.get(third_detail), "недели собрана"
            )
            self.assertEqual(AchievementNotice.objects.count(), old_notices)
