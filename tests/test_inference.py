"""Проверки публичного ML-интерфейса без весов, GPU и Django."""

import json
import subprocess
import sys
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.urls import reverse

from pylemos import models
from pylemos.pipelines.batch_analysis import analyze_files

from .test_diary import image_bytes


class InferenceTests(SimpleTestCase):
    def test_web_and_batch_use_public_interface(self) -> None:
        data = image_bytes("PNG")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "snack.png"
            path.write_bytes(data)
            with patch(
                "pylemos.models.analyze_image", wraps=models.analyze_image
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
        direct = models.analyze_image(BytesIO(data))
        self.assertEqual(direct, models.AnalysisResult("unavailable"))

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
            )
            entries = json.loads(result.stdout)
        self.assertEqual(entries[0]["status"], "unavailable")
        self.assertEqual(entries[0]["detections"], [])
        self.assertIsNone(entries[0]["nutrition"])
        self.assertEqual(entries[1]["status"], "invalid_image")
