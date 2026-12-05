"""Проверки аккаунтов, доступа к дневнику и валидации фото."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from detections.forms import MAX_PHOTO_BYTES
from detections.models import DiaryEntry
from pylemos.models import AnalysisResult, Detection


if TYPE_CHECKING:
    from django.test.client import _MonkeyPatchedWSGIResponse


def image_bytes(format_name: str) -> bytes:
    output = BytesIO()
    Image.new("RGB", (8, 8), "gold").save(output, format_name)
    return output.getvalue()


def analyze_and_save(
    client: Client, data: dict[str, object]
) -> _MonkeyPatchedWSGIResponse:
    url = reverse("detections:analyze")
    preview = client.post(url, data, HTTP_ACCEPT="application/json")
    if preview.status_code != 200:
        return preview
    result = preview.json()
    return client.post(
        url,
        {
            "intent": "save",
            "draft_id": result["draft_id"],
            "revision": result["revision"],
        },
    )


class DiaryTests(TestCase):
    def setUp(self) -> None:
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.media = Path(media)

    def test_account_and_private_entries(self) -> None:
        password = "kF!7sV3p2-QzA"
        register = reverse("detections:register")
        login = reverse("detections:login")
        logout = reverse("detections:logout")
        history = reverse("detections:history")
        for username, repeated in (("bad name", password), ("owner", "wrong")):
            with self.subTest(username=username):
                response = self.client.post(
                    register,
                    {
                        "username": username,
                        "password1": password,
                        "password2": repeated,
                    },
                )
                self.assertTrue(response.context["form"].errors)
        users = get_user_model()
        for username in ("owner", "reader"):
            response = self.client.post(
                register,
                {
                    "username": username,
                    "password1": password,
                    "password2": password,
                },
            )
            self.assertRedirects(response, login)
        entry = DiaryEntry.objects.create(
            owner=users.objects.get(username="owner"), title="Личная запись"
        )
        detail = reverse("detections:snack_detail", args=[entry.pk])
        response = self.client.post(
            login, {"username": "owner", "password": "wrong"}
        )
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertRedirects(
            self.client.post(
                login, {"username": "owner", "password": password}
            ),
            history,
        )
        self.assertContains(self.client.get(history), entry.title)
        self.assertNotContains(
            self.client.get(history), "Пример фото и состава"
        )
        self.assertContains(self.client.get(detail), entry.title)
        self.assertEqual(self.client.get(logout).status_code, 405)
        self.assertRedirects(
            self.client.post(logout), reverse("detections:today")
        )
        self.assertRedirects(self.client.get(detail), f"{login}?next={detail}")
        self.assertRedirects(
            self.client.post(
                login, {"username": "reader", "password": password}
            ),
            history,
        )
        self.assertNotContains(self.client.get(history), entry.title)
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_save_list_progress_and_delete(self) -> None:
        users = get_user_model()
        owner = users.objects.create_user(username="owner")
        reader = users.objects.create_user(username="reader")
        history = reverse("detections:history")
        self.client.force_login(owner)
        self.assertContains(self.client.get(history), "перекусов пока нет")

        for fruit, mass in (("apple", "153.5"), ("banana", ""), ("pear", "")):
            result = AnalysisResult(
                "ok", (Detection(fruit, 0.9, (0, 0, 2, 2)),)
            )
            with patch("pylemos.models.analyze_image", return_value=result):
                response = analyze_and_save(
                    self.client,
                    {
                        "mass_grams": mass,
                        "fruits": ["pear", "orange"],
                        "photo": SimpleUploadedFile(
                            "photo.jpg", image_bytes("PNG")
                        ),
                    },
                )
            entry = DiaryEntry.objects.for_owner(owner).first()
            assert entry is not None
            self.assertRedirects(
                response, reverse("detections:snack_detail", args=[entry.pk])
            )
            self.assertEqual(entry.fruits, [fruit])
            self.assertEqual(entry.photo.name[-4:], ".png")
            self.assertEqual(entry.mass_grams, Decimal(mass) if mass else None)

        # Фиксированные даты проверяют группировку и границу недель.
        entries = DiaryEntry.objects.for_owner(owner)
        for entry, day in zip(entries, (2, 4, 4), strict=True):
            entry.recorded_at = datetime(2026, 12, day, 9, tzinfo=timezone.utc)
            entry.save(update_fields=["recorded_at"])
        apple = entries.get(title="Яблоко")
        detail = reverse("detections:snack_detail", args=[apple.pk])
        photo = reverse("detections:snack_photo", args=[apple.pk])
        thumbnail = reverse("detections:snack_thumbnail", args=[apple.pk])
        annotation = reverse("detections:snack_annotation", args=[apple.pk])
        delete = reverse("detections:snack_delete", args=[apple.pk])
        raw_photo = f"/media/{apple.photo.name}"

        with patch(
            "detections.views.timezone.localdate",
            return_value=date(2026, 12, 4),
        ):
            response = self.client.get(history)
            self.assertContains(response, 'class="snacks"', count=2)
            self.assertContains(response, "Состав определён моделью", count=3)
            self.assertContains(
                self.client.get(f"{history}?period=today"), thumbnail
            )
            DiaryEntry.objects.create(
                owner=owner,
                title="Прошлая неделя",
                fruits=["orange"],
                recorded_at=datetime(2026, 11, 29, 9, tzinfo=timezone.utc),
            )
            response = self.client.get(reverse("detections:today"))
            self.assertEqual(response.context["completed_days"], 2)
            self.assertCountEqual(
                [snack.title for snack in response.context["today_snacks"]],
                ["Яблоко", "Банан"],
            )
            self.assertTrue(response.context["fruits"][2]["unlocked"])
            self.assertFalse(response.context["fruits"][3]["unlocked"])

        self.assertContains(self.client.get(detail), "153,5")
        response = self.client.get(photo)
        self.assertEqual(
            b"".join(response.streaming_content), image_bytes("PNG")
        )
        marked = self.client.get(annotation)
        self.assertEqual(marked.status_code, 200)
        with Image.open(BytesIO(b"".join(marked.streaming_content))) as image:
            self.assertEqual(image.size, (8, 8))
            self.assertNotEqual(image.getpixel((0, 0)), (255, 215, 0))
        self.assertIn("private", response.headers["Cache-Control"])
        self.assertEqual(self.client.get(raw_photo).status_code, 404)

        self.client.force_login(reader)
        self.assertContains(self.client.get(history), "перекусов пока нет")
        result = AnalysisResult(
            "ok", (Detection("orange", 0.9, (0, 0, 2, 2)),)
        )
        with patch("pylemos.models.analyze_image", return_value=result):
            response = analyze_and_save(
                self.client,
                {
                    "photo": SimpleUploadedFile(
                        "photo.jpg", image_bytes("JPEG")
                    ),
                },
            )
        self.assertEqual(response.status_code, 302)
        reader_detail = response.headers["Location"]
        self.assertContains(self.client.get(history), "Апельсин")
        self.assertNotContains(self.client.get(history), "Яблоко")
        for url in (
            detail,
            photo,
            annotation,
            thumbnail,
            delete,
            raw_photo,
            f"/media/{apple.annotation.name}",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(delete).status_code, 404)
        self.assertTrue(entries.filter(pk=apple.pk).exists())

        self.client.force_login(owner)
        self.assertNotContains(
            self.client.get(history), f'href="{reader_detail}"'
        )
        self.assertContains(self.client.get(delete), "Удалить перекус?")
        self.assertTrue(entries.filter(pk=apple.pk).exists())
        self.assertEqual(
            self.client.post(detail, {"title": "Изменено"}).status_code, 405
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(delete), history)
        self.assertFalse(entries.filter(pk=apple.pk).exists())
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.assertFalse((self.media / apple.photo.name).exists())
        self.assertFalse((self.media / apple.annotation.name).exists())
        self.assertFalse((self.media / apple.thumbnail.name).exists())

    def test_upload_checks_bytes_and_does_not_create_entries(self) -> None:
        analyze = reverse("detections:analyze")
        png = image_bytes("PNG")
        jpeg = image_bytes("JPEG")
        cases = (
            ("JPEG", "valid.jpg", jpeg, 503),
            ("PNG", "valid.png", png, 503),
            ("GIF", "valid.gif", image_bytes("GIF"), 400),
            ("Подмена расширения", "fake.png", image_bytes("GIF"), 400),
            ("Повреждённый PNG", "broken.png", png[:-16], 400),
            ("Повреждённый JPEG", "broken.jpg", jpeg[:-12], 400),
            ("Пустой", "empty.png", b"", 400),
            ("Сверх лимита", "big.png", png.ljust(MAX_PHOTO_BYTES + 1), 400),
        )
        for label, name, data, status in cases:
            with self.subTest(label=label):
                with patch.dict("os.environ", {"PYLEMOS_MODEL_WEIGHTS": ""}):
                    response = self.client.post(
                        analyze,
                        {"photo": SimpleUploadedFile(name, data, "image/png")},
                        HTTP_ACCEPT="application/json",
                    )
                self.assertEqual(response.status_code, status)
                result = response.json()
                if status == 503:
                    self.assertEqual(
                        result["status"], "Распознавание пока недоступно"
                    )
                    self.assertIn("PYLEMOS_MODEL_WEIGHTS", result["errors"][0])
                else:
                    self.assertEqual(result["status"], "")
                    self.assertTrue(result["errors"])

        def submission(
            name: str, data: bytes, fruit: str
        ) -> dict[str, object]:
            return {
                "intent": "save",
                "fruits": [fruit],
                "photo": SimpleUploadedFile(name, data, "image/png"),
            }

        self.assertEqual(
            self.client.post(
                analyze, submission("photo.png", png, "apple")
            ).status_code,
            302,
        )
        owner = get_user_model().objects.create_user(username="owner")
        self.client.force_login(owner)
        for label, name, data, status in cases:
            if status == 400:
                with self.subTest(submission=label):
                    response = self.client.post(
                        analyze,
                        {
                            **submission(name, data, "apple"),
                            "intent": "analyze",
                        },
                    )
                    self.assertEqual(response.status_code, 400)
        self.assertFalse(DiaryEntry.objects.exists())
        self.assertFalse(list(self.media.rglob("*")))

    def test_failed_analysis_does_not_save_photo_or_composition(self) -> None:
        owner = get_user_model().objects.create_user(username="owner")
        self.client.force_login(owner)
        analyze = reverse("detections:analyze")
        self.assertNotContains(self.client.get(analyze), 'name="fruits"')
        for weights in ("", "missing.pt"):
            with (
                self.subTest(weights=weights),
                patch.dict("os.environ", {"PYLEMOS_MODEL_WEIGHTS": weights}),
            ):
                response = self.client.post(
                    analyze,
                    {
                        "photo": SimpleUploadedFile(
                            "photo", image_bytes("PNG")
                        ),
                        "mass_grams": "135",
                        "fruits": ["apple"],
                        "composition_source": "model",
                    },
                )
                self.assertContains(
                    response, "PYLEMOS_MODEL_WEIGHTS", status_code=503
                )
        with (
            patch(
                "detections.views.resolve_weights",
                return_value=Path("detector.pt"),
            ),
            patch.dict("os.environ", {"PYLEMOS_MODEL_WEIGHTS": "detector.pt"}),
            patch("pylemos.models.yolo.load_detector") as load,
            self.assertLogs("pylemos.models.yolo", level="ERROR"),
        ):
            load.return_value.predict.side_effect = RuntimeError()
            response = self.client.post(
                analyze,
                {
                    "photo": SimpleUploadedFile("photo", image_bytes("PNG")),
                },
            )
        self.assertContains(
            response, "Ошибка при обработке фото моделью", status_code=503
        )
        self.assertFalse(DiaryEntry.objects.exists())
        self.assertFalse(list(self.media.rglob("*")))
