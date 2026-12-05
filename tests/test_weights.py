"""Проверки выбора и замены локальных весов без инференса."""

import os
import pickle
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import SiteSettings
from pylemos.models import AnalysisResult
from pylemos.models.yolo import load_detector

from .test_diary import image_bytes
from django.core.files.uploadedfile import SimpleUploadedFile


class WeightTests(TestCase):
    def test_admin_lists_local_files_and_uses_selection(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            weights = root / "artifacts" / "test.pt"
            weights.parent.mkdir()
            with ZipFile(weights, "w") as archive:
                archive.writestr(
                    "checkpoint/data.pkl",
                    pickle.dumps(
                        {"task": "detect", "names": {0: "apple", 1: "banana"}},
                        protocol=2,
                    ),
                )
            outside = root / "private" / "outside.pt"
            outside.parent.mkdir()
            outside.touch()
            (root / "alias.pt").symlink_to(outside)
            self.client.force_login(
                get_user_model().objects.create_superuser("admin")
            )
            url = reverse("admin:core_sitesettings_change")
            data = {
                "nutrition_mode": "model",
                "confidence_threshold": "0.61",
                "_save": "1",
            }
            with (
                self.settings(
                    BASE_DIR=root / "src", MEDIA_ROOT=root / "media"
                ),
                patch.dict(os.environ, {"PYLEMOS_MODEL_WEIGHTS": ""}),
                patch("pylemos.models.yolo.load_detector") as load,
            ):
                options = self.client.get(url)
                self.assertContains(options, "artifacts/test.pt")
                self.assertNotContains(options, "alias.pt")
                for path in ("alias.pt", "private/outside.pt", str(outside)):
                    with self.subTest(path=path):
                        rejected = self.client.post(
                            url, {**data, "model_weights": path}
                        )
                        self.assertEqual(rejected.status_code, 200)
                        self.assertEqual(
                            SiteSettings.get_solo().model_weights, ""
                        )
                digest = sha256(weights.read_bytes()).hexdigest()
                selection = {**data, "model_weights": "artifacts/test.pt"}
                with patch(
                    "pylemos.models.analyze_image",
                    return_value=AnalysisResult(
                        "ok",
                        weights_version=f"sha256:{digest}",
                        supported_classes=("apple", "banana"),
                    ),
                ) as verify:
                    self.assertEqual(
                        self.client.post(url, selection).status_code, 302
                    )
                verify.assert_called_once()
                site = SiteSettings.get_solo()
                self.assertEqual(site.model_weights, "artifacts/test.pt")
                active = site.active_weights
                snapshot = root / active["path"]
                self.assertEqual(snapshot.read_bytes(), weights.read_bytes())
                weights.write_bytes(b"broken")
                (weights.parent / "other.pt").write_bytes(b"broken")
                with patch(
                    "pylemos.models.analyze_image",
                    return_value=AnalysisResult(
                        "unavailable", error="Повреждённые веса"
                    ),
                ) as verify:
                    saved = self.client.post(url, selection)
                    self.assertEqual(saved.status_code, 302)
                    verify.assert_not_called()
                    for attempt in (
                        {**data, "model_weights": "artifacts/other.pt"},
                        {**selection, "_activate_weights": "1"},
                    ):
                        with self.subTest(attempt=attempt):
                            failed = self.client.post(url, attempt)
                            self.assertContains(failed, "Повреждённые веса")
                            site = SiteSettings.get_solo()
                            self.assertEqual(
                                site.model_weights, "artifacts/test.pt"
                            )
                            self.assertEqual(site.active_weights, active)
                self.assertEqual(
                    sha256(snapshot.read_bytes()).hexdigest(), digest
                )
                admin_page = self.client.get(url)
                self.assertContains(admin_page, digest)
                self.assertContains(admin_page, "apple, banana")
                self.assertContains(admin_page, "orange, pear")
                load.assert_not_called()
                with patch(
                    "pylemos.models.analyze_image",
                    return_value=AnalysisResult("ok"),
                ) as inference:
                    result = self.client.post(
                        reverse("detections:analyze"),
                        {
                            "photo": SimpleUploadedFile(
                                "test.png", image_bytes("PNG")
                            )
                        },
                        HTTP_ACCEPT="application/json",
                    )
                self.assertEqual(result.status_code, 200)
                self.assertEqual(
                    inference.call_args.kwargs,
                    {"weights": snapshot, "confidence_threshold": 0.61},
                )

    def test_atomic_replacement_invalidates_cached_model(self) -> None:
        ultralytics = ModuleType("ultralytics")
        loader = Mock(
            return_value=SimpleNamespace(names={0: "apple"}, task="detect")
        )
        ultralytics.YOLO = loader
        with (
            TemporaryDirectory() as directory,
            patch.dict("sys.modules", {"ultralytics": ultralytics}),
        ):
            weights = Path(directory) / "model.pt"
            weights.write_bytes(b"first")
            first = load_detector(weights)
            self.assertIs(load_detector(weights), first)
            replacement = weights.with_suffix(".tmp")
            replacement.write_bytes(b"other")
            original_mtime = weights.stat().st_mtime_ns
            os.utime(replacement, ns=(original_mtime, original_mtime))
            replacement.replace(weights)
            second = load_detector(weights)
            self.assertEqual(loader.call_count, 2)
            self.assertEqual(
                second.weights_version,
                "sha256:" + sha256(b"other").hexdigest(),
            )
            self.assertNotEqual(first.weights_version, second.weights_version)
