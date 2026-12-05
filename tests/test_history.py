"""Проверки пагинации личного и демонстрационного дневника."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from detections.models import DiaryEntry
from detections.today_preview import DEMO_SNACKS


class HistoryTests(TestCase):
    def setUp(self) -> None:
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username="owner")
        self.other = user_model.objects.create_user(username="other")
        self.history = reverse("detections:history")
        self.client.force_login(self.owner)
        self.now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)

    def test_owner_pages_preserve_order_and_group_only_the_slice(self) -> None:
        entries = DiaryEntry.objects.bulk_create(
            DiaryEntry(
                owner=self.owner,
                title=f"Перекус {index}",
                recorded_at=self.now - timedelta(days=int(index < 17)),
            )
            for index in range(45)
        )
        DiaryEntry.objects.create(
            owner=self.other, title="Чужой перекус", recorded_at=self.now
        )
        for number, groups in ((1, 1), (2, 2), (3, 1)):
            with self.subTest(page=number):
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(self.history, {"page": number})
                self.assertEqual(response.status_code, 200)
                start = (number - 1) * 20
                self.assertEqual(
                    list(response.context["snacks"]),
                    list(reversed(entries))[start : start + 20],
                )
                self.assertContains(response, 'class="snacks"', count=groups)
                self.assertContains(
                    response, f"Страница {number} из 3", count=2
                )
                self.assertContains(
                    response, 'rel="prev"', count=0 if number == 1 else 2
                )
                self.assertContains(
                    response, 'rel="next"', count=0 if number == 3 else 2
                )
                self.assertNotContains(response, "Чужой перекус")
                diary_sql = [
                    query["sql"]
                    for query in queries
                    if "detections_diaryentry" in query["sql"]
                ]
                self.assertEqual(len(diary_sql), 2)
                self.assertIn("COUNT(", diary_sql[0])
                self.assertIn("LIMIT ", diary_sql[1])
                if start:
                    self.assertIn(f"OFFSET {start}", diary_sql[1])

    def test_page_normalization(self) -> None:
        DiaryEntry.objects.bulk_create(
            DiaryEntry(owner=self.owner, title="Перекус") for _ in range(21)
        )
        for page, number in (
            ("", 1),
            ("ошибка", 1),
            ("1.5", 1),
            ("2_0", 1),
            ("0", 1),
            ("-2", 1),
            ("9999999999999", 2),
            ("9" * 5000, 2),
        ):
            with self.subTest(page=page):
                response = self.client.get(self.history, {"page": page})
                self.assertEqual(response.context["page_obj"].number, number)

    def test_empty_diary(self) -> None:
        response = self.client.get(self.history, {"page": 99})
        self.assertEqual(response.context["page_obj"].number, 1)
        self.assertContains(response, "За этот период перекусов пока нет.")
        self.assertNotContains(response, 'name="ids"')

    def test_period_and_date_filters_are_applied_before_pagination(
        self,
    ) -> None:
        DiaryEntry.objects.bulk_create(
            DiaryEntry(owner=self.owner, title="Сегодня", recorded_at=self.now)
            for _ in range(21)
        )
        DiaryEntry.objects.create(
            owner=self.owner,
            title="Другой день",
            recorded_at=self.now - timedelta(days=1),
        )
        with patch(
            "detections.views.timezone.localdate", return_value=self.now.date()
        ):
            for filters, query in (
                ({"period": "today"}, "period=today"),
                ({"date": "2026-12-04"}, "date=2026-12-04"),
            ):
                with self.subTest(filters=filters):
                    first = self.client.get(self.history, filters)
                    self.assertContains(
                        first, f'href="?{query}&amp;page=2"', count=2
                    )
                    second = self.client.get(
                        self.history, {**filters, "page": "2"}
                    )
                    self.assertContains(
                        second, f'href="?{query}&amp;page=1"', count=2
                    )
                    snacks = list(second.context["snacks"])
                    self.assertEqual(
                        [snack.day for snack in snacks], [date(2026, 12, 4)]
                    )
                    self.assertNotContains(second, "Другой день")
                    detail = reverse(
                        "detections:snack_detail", args=[snacks[0].pk]
                    )
                    self.assertContains(
                        second, f'href="{detail}?{query}&amp;page=2"'
                    )
                    returned = self.client.get(
                        detail, {**filters, "page": "2"}
                    )
                    self.assertContains(
                        returned, f'href="{self.history}?{query}&amp;page=2"'
                    )

    def test_local_midnight_and_today_limit(self) -> None:
        midnight = datetime(2026, 12, 3, 21, tzinfo=timezone.utc)
        counts = {"apple": 1}
        with self.settings(TIME_ZONE="Europe/Moscow"):
            for offset in (-1, 0, 1, 2, 3, 4, 5, 6, 86400):
                DiaryEntry.objects.create(
                    owner=self.owner,
                    title=f"Запись {offset}",
                    recorded_at=midnight + timedelta(seconds=offset),
                    composition_source="model",
                    analysis_result={
                        "status": "ok",
                        "confirmed_counts": counts,
                    },
                )
            history = self.client.get(self.history, {"date": "2026-12-04"})
            self.assertEqual(len(history.context["snacks"]), 7)
            with patch(
                "detections.views.timezone.localdate",
                return_value=self.now.date(),
            ):
                today = self.client.get(reverse("detections:today"))
            self.assertEqual(len(today.context["today_snacks"]), 5)
            self.assertTrue(today.context["fruits"][0]["unlocked"])
            self.assertContains(today, f"{self.history}?date=2026-12-04")

    def test_demo_pages_keep_preview_label_and_demo_cards(self) -> None:
        self.client.logout()
        with patch("detections.views.HISTORY_PAGE_SIZE", 1):
            for number, snack in enumerate(DEMO_SNACKS, start=1):
                with self.subTest(page=number):
                    response = self.client.get(self.history, {"page": number})
                    self.assertEqual(list(response.context["snacks"]), [snack])
                    self.assertContains(response, "Демонстрационный дневник.")
                    self.assertContains(
                        response, f"Страница {number} из 2", count=2
                    )
                    self.assertNotContains(response, 'name="ids"')
            today = self.client.get(
                self.history, {"period": "today", "page": "99"}
            )
            self.assertEqual(list(today.context["snacks"]), [DEMO_SNACKS[0]])
            self.assertContains(today, "Страница 1 из 1", count=2)
        self.client.force_login(self.owner)
        empty = self.client.get(
            self.history, {"preview": "empty", "page": "2"}
        )
        self.assertContains(empty, "Демонстрационный дневник.")
        self.assertContains(empty, "За этот период перекусов пока нет.")
