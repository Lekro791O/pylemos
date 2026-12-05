"""Проверки правил оценки детекций и публикации набора VOC."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pylemos.datasets.voc import convert_voc_dataset
from pylemos.evaluation.detection import ClassMetrics
from pylemos.models import Detection

from .test_diary import image_bytes


class EvaluationTests(TestCase):
    def test_confidence_order_same_class_matched_once_and_count_mae(
        self,
    ) -> None:
        metrics = ClassMetrics()
        metrics.add(
            [
                Detection("apple", 0.8, (0, 0, 2, 2)),
                Detection("apple", 0.9, (0, 0, 2, 1)),
            ],
            [(0, 0, 2, 2)],
            0.5,
        )
        metrics.add([], [], 0.5)
        self.assertEqual(
            metrics.report(),
            {
                "ground_truth": 1,
                "detections": 2,
                "true_positives": 1,
                "precision": 0.5,
                "recall": 1.0,
                "mean_matched_iou": 0.5,
                "count_mae": 0.5,
            },
        )

    def test_voc_failure_preserves_previous_set_and_rerun_drops_old_files(
        self,
    ) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        source = root / "raw"
        output = root / "ready"
        for split in ("train", "test"):
            (source / split).mkdir(parents=True)
            self.add_voc(source / split, "fruit")
        convert_voc_dataset(source, output)
        label = output / "labels" / "train" / "fruit.txt"
        self.assertEqual(
            label.read_text(), "0 0.250000 0.250000 0.500000 0.500000"
        )
        for coordinates in (
            "<ymin>0</ymin><xmax>4</xmax><ymax>4</ymax>",
            "<xmin>NaN</xmin><ymin>0</ymin><xmax>4</xmax><ymax>4</ymax>",
            "<xmin>-1</xmin><ymin>0</ymin><xmax>4</xmax><ymax>4</ymax>",
        ):
            with self.subTest(coordinates=coordinates):
                self.add_voc(source / "train", "fruit", coordinates)
                with self.assertRaises(ValueError):
                    convert_voc_dataset(source, output)
                self.assertTrue(label.exists())
        self.add_voc(source / "train", "fruit")
        duplicate = source / "train" / "copy.xml"
        duplicate.write_bytes((source / "train" / "fruit.xml").read_bytes())
        with self.assertRaisesRegex(ValueError, "Совпадающие имена"):
            convert_voc_dataset(source, output)
        duplicate.unlink()
        (source / "train" / "fruit.xml").unlink()
        self.add_voc(source / "train", "fresh")
        convert_voc_dataset(source, output)
        self.assertFalse(label.exists())
        self.assertFalse((output / "images" / "train" / "fruit.png").exists())
        self.assertTrue((output / "labels" / "train" / "fresh.txt").exists())

    @staticmethod
    def add_voc(folder: Path, stem: str, coordinates: str = "") -> None:
        (folder / f"{stem}.png").write_bytes(image_bytes("PNG"))
        bounds = coordinates or (
            "<xmin>0</xmin><ymin>0</ymin><xmax>4</xmax><ymax>4</ymax>"
        )
        (folder / f"{stem}.xml").write_text(
            f"<annotation><filename>{stem}.png</filename>"
            f"<object><name>apple</name><bndbox>{bounds}</bndbox></object>"
            "</annotation>",
            encoding="utf-8",
        )
