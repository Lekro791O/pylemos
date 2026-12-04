"""Проверки публичного ML-интерфейса без весов и GPU."""

import json
import os
import subprocess
import sys
from base64 import b64decode
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from pylemos import models
from pylemos.pipelines.batch_analysis import analyze_files

from .test_diary import image_bytes


class InferenceTests(TestCase):
    def test_web_and_batch_use_public_interface(self) -> None:
        data = image_bytes("PNG")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "snack.png"
            path.write_bytes(data)
            with patch(
                "pylemos.models.analyze_image",
                return_value=models.AnalysisResult("unavailable"),
            ) as run:
                preview = self.client.post(
                    reverse("detections:analyze"),
                    {"photo": SimpleUploadedFile("snack.png", data)},
                    HTTP_ACCEPT="application/json",
                )
                batch = analyze_files([path])
                self.assertEqual(run.call_count, 2)

        self.assertEqual(
            preview.json()["status"], "Распознавание пока недоступно"
        )
        self.assertEqual(batch[0]["status"], "unavailable")
        self.assertEqual(batch[0]["detections"], ())
        self.assertIsNone(batch[0]["nutrition"])
        self.assertEqual(preview.status_code, 503)

    def test_batch_preserves_optional_model_nutrition(self) -> None:
        nutrition = models.ModelNutrition(
            "partial", 40, 1, 0.2, 5, 65, ("banana",)
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "snack.png"
            path.write_bytes(image_bytes("PNG"))
            with patch(
                "pylemos.models.analyze_image",
                return_value=models.AnalysisResult("ok", nutrition=nutrition),
            ) as analyze:
                batch = analyze_files([path])
        analyze.assert_called_once()
        self.assertEqual(batch[0]["nutrition"], asdict(nutrition))

    def test_empty_analysis_keeps_original_pixels_in_both_entry_points(
        self,
    ) -> None:
        image = image_bytes("PNG")
        with (
            TemporaryDirectory() as directory,
            patch(
                "pylemos.models.analyze_image",
                return_value=models.AnalysisResult(
                    "ok", supported_classes=("apple", "banana", "orange")
                ),
            ),
        ):
            path = Path(directory) / "snack.png"
            path.write_bytes(image)
            (entry,) = analyze_files([path], annotations=path.parent / "out")
            preview = self.client.post(
                reverse("detections:analyze"),
                {"photo": SimpleUploadedFile(path.name, image)},
                HTTP_ACCEPT="application/json",
            )
            data = preview.json()
            self.assertEqual(preview.status_code, 200)
            self.assertEqual(data["counts"], entry["counts"])
            self.assertEqual(data["counts"], {})
            self.assertEqual(data["detections"], [])
            annotated = b64decode(data["annotated_image"].partition(",")[2])
            self.assertEqual(annotated, image)
            self.assertEqual(
                annotated, Path(str(entry["annotated_image"])).read_bytes()
            )

    def test_cli_batch_without_django(self) -> None:
        with TemporaryDirectory() as directory:
            image = Path(directory) / "snack.png"
            image.write_bytes(image_bytes("PNG"))
            command = (
                "import sys; from pylemos.cli import main; main(); "
                "assert 'django' not in sys.modules"
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    command,
                    "batch-analyze",
                    str(image),
                    str(image.with_suffix(".missing")),
                ],
                check=True,
                capture_output=True,
                text=True,
                env=os.environ | {"PYLEMOS_MODEL_WEIGHTS": ""},
            )
            entries = json.loads(result.stdout)
        self.assertEqual(entries[0]["status"], "unavailable")
        self.assertEqual(entries[0]["detections"], [])
        self.assertIsNone(entries[0]["nutrition"])
        self.assertEqual(entries[1]["status"], "invalid_image")
