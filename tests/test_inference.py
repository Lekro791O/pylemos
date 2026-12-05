"""Проверки публичного ML-интерфейса без весов и GPU."""

import json
import os
import subprocess
import sys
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
            with self.settings(MEDIA_ROOT=directory):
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
            with self.settings(MEDIA_ROOT=directory):
                annotated = b"".join(
                    self.client.get(data["annotated_image"]).streaming_content
                )
            self.assertEqual(annotated, image)
            self.assertEqual(
                annotated, Path(str(entry["annotated_image"])).read_bytes()
            )

    def test_cli_batch_without_django(self) -> None:
        with TemporaryDirectory() as directory:
            image = Path(directory) / "snack.png"
            image.write_bytes(image_bytes("PNG"))
            command = (
                "import sys; from pylemos.cli import main\n"
                "try: main()\n"
                "finally: assert 'django' not in sys.modules\n"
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
                check=False,
                capture_output=True,
                text=True,
                env=os.environ | {"PYLEMOS_MODEL_WEIGHTS": ""},
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("invalid_image", result.stderr)
            self.assertIn("unavailable", result.stderr)
            entries = json.loads(result.stdout)
        self.assertEqual(entries[0]["status"], "unavailable")
        self.assertEqual(entries[0]["detections"], [])
        self.assertIsNone(entries[0]["nutrition"])
        self.assertEqual(entries[1]["status"], "invalid_image")

    def test_batch_continues_after_annotation_and_inference_failures(
        self,
    ) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "photo.png"
            path.write_bytes(image_bytes("PNG"))
            output = root / "annotated"
            (output / "2-photo.png").mkdir(parents=True)
            result = models.AnalysisResult(
                "ok", (models.Detection("apple", 0.9, (0, 0, 2, 2)),)
            )
            with (
                patch(
                    "pylemos.models.analyze_image",
                    side_effect=(RuntimeError("inference"), result, result),
                ),
                self.assertLogs(
                    "pylemos.pipelines.batch_analysis", level="ERROR"
                ),
            ):
                rows = analyze_files([path, path, path], annotations=output)
            self.assertEqual(
                [row["status"] for row in rows],
                ["unavailable", "annotation_error", "ok"],
            )
            self.assertEqual(rows[1]["counts"], {"apple": 1})
            self.assertTrue((output / "3-photo.png").is_file())
