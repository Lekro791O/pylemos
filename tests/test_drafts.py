"""Проверки повторного использования и доступа к результату анализа."""

from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import NutritionMode, SiteSettings
from detections.models import AnalysisDraft, DiaryEntry
from pylemos.models import AnalysisResult, Detection

from .test_diary import image_bytes


class DraftTests(TestCase):
    def test_analysis_refresh_and_idempotent_save(self) -> None:
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        owner = get_user_model().objects.create_user("owner")
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(owner)
        url = reverse("detections:analyze")
        result = AnalysisResult(
            "ok",
            (Detection("apple", 0.9, (0, 0, 2, 2)),),
            weights_version="sha256:example",
        )
        with patch("pylemos.models.analyze_image", return_value=result) as ml:
            preview = self.client.post(
                url,
                {"photo": SimpleUploadedFile("a.png", image_bytes("PNG"))},
                HTTP_ACCEPT="application/json",
            ).json()
            site = SiteSettings.get_solo()
            site.confidence_threshold = 1
            site.model_weights = "missing.pt"
            site.nutrition_mode = NutritionMode.MODEL
            site.manual_mass_enabled = False
            site.save()
            refresh = {
                "intent": "refresh",
                "draft_id": preview["draft_id"],
                "mass_grams": "123",
            }
            updated = self.client.post(
                url, refresh, HTTP_ACCEPT="application/json"
            ).json()
            self.assertEqual(updated["mass_grams"], 123)
            self.assertEqual(updated["confidence_threshold"], 0.30)
            self.assertEqual(updated["nutrition"]["method"], "reference")
            rejected = self.client.post(
                url,
                {**refresh, "mass_grams": "-1"},
                HTTP_ACCEPT="application/json",
            )
            self.assertEqual(rejected.status_code, 400)
            save = {
                "intent": "save",
                "draft_id": preview["draft_id"],
                "revision": updated["revision"],
                "mass_grams": "999",
            }
            other = Client()
            other.force_login(outsider)
            self.assertEqual(other.post(url, save).status_code, 404)
            photo = self.client.get(preview["annotated_image"])
            self.assertEqual(photo.headers["Content-Type"], "image/png")
            photo.close()
            self.assertEqual(
                other.get(preview["annotated_image"]).status_code, 404
            )
            first = self.client.post(url, save)
            second = self.client.post(url, save)
            self.assertEqual(first.status_code, 302)
            self.assertEqual(
                first.headers["Location"], second.headers["Location"]
            )
            snack = DiaryEntry.objects.get()
            self.assertEqual(snack.mass_grams, 123)
            self.assertEqual(
                snack.analysis_result["weights_version"], "sha256:example"
            )
            ml.assert_called_once()

        AnalysisDraft.objects.update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.client.post(url, save).status_code, 410)
        self.assertEqual(
            self.client.get(preview["annotated_image"]).status_code, 404
        )
        draft = AnalysisDraft.objects.get()
        storage, name = draft.photo.storage, draft.photo.name
        with self.captureOnCommitCallbacks(execute=True):
            call_command("clear_analysis_drafts")
        self.assertFalse(storage.exists(str(name)))
        self.assertTrue(snack.photo.storage.exists(str(snack.photo.name)))

    def test_guest_session_expiry_and_rate_limit(self) -> None:
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(
            self.settings(
                MEDIA_ROOT=media,
                GUEST_ANALYSIS_LIMIT=2,
                TRUST_PROXY_HEADERS=False,
            )
        )
        url = reverse("detections:analyze")

        def upload(client: Client, forwarded_ip: str) -> dict[str, object]:
            return dict(
                client.post(
                    url,
                    {"photo": SimpleUploadedFile("a.png", image_bytes("PNG"))},
                    HTTP_ACCEPT="application/json",
                    HTTP_X_REAL_IP=forwarded_ip,
                ).json()
            )

        with patch(
            "pylemos.models.analyze_image", return_value=AnalysisResult("ok")
        ) as detector:
            another = Client()
            first = upload(self.client, "10.0.0.1")
            second = upload(another, "10.0.0.2")
            link = str(first["annotated_image"])
            self.assertEqual(self.client.get(link).status_code, 200)
            self.assertEqual(another.get(link).status_code, 404)
            self.assertNotEqual(first["draft_id"], second["draft_id"])
            limited = self.client.post(url, HTTP_X_REAL_IP="10.0.0.3")
            self.assertEqual(limited.status_code, 429)
            self.assertGreater(int(limited.headers["Retry-After"]), 0)
            self.assertEqual(detector.call_count, 2)
        AnalysisDraft.objects.update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.client.get(link).status_code, 404)
