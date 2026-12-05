"""Оценка общего детектора на явно выбранной размеченной выборке."""

from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from pylemos import models
from pylemos.datasets.yolo import file_sha256, labeled_images, read_boxes
from pylemos.evaluation.detection import ClassMetrics
from pylemos.models.yolo import DEVICE, IMAGE_SIZE, IOU, RECT


def evaluate_detector(
    dataset: Path,
    weights: Path,
    *,
    data_version: str,
    split: str,
    classes: tuple[str, ...],
    confidence: float,
    match_iou: float,
) -> dict[str, object]:
    pairs = list(labeled_images(dataset))
    manifest = sha256()
    for path in sorted(path for pair in pairs for path in pair):
        digest = file_sha256(path)
        key = path.relative_to(dataset).as_posix()
        manifest.update(f"{digest}  {key}\n".encode())
    weights_digest = file_sha256(weights)
    metrics = {name: ClassMetrics() for name in classes}
    for photo, label in pairs:
        truth = read_boxes(photo, label, classes)
        with photo.open("rb") as stream:
            result = models.analyze_image(
                stream,
                confidence_threshold=confidence,
                weights=weights,
            )
        if result.status != "ok":
            raise ValueError(f"{photo}: {result.error or 'сбой инференса'}")
        if result.weights_version != f"sha256:{weights_digest}":
            raise ValueError("Файл весов изменился во время оценки.")
        for name, summary in metrics.items():
            summary.add(
                [
                    item
                    for item in result.detections
                    if item.class_name == name
                ],
                truth[name],
                match_iou,
            )
    return {
        "dataset": {
            "path": str(dataset),
            "version": data_version,
            "split": split,
            "manifest_sha256": manifest.hexdigest(),
            "images": len(pairs),
            "label_classes": classes,
        },
        "weights": {"path": str(weights), "sha256": weights_digest},
        "inference": {
            "confidence": confidence,
            "nms_iou": IOU,
            "image_size": IMAGE_SIZE,
            "device": DEVICE,
            "rect": RECT,
            "ultralytics": package_version("ultralytics"),
            "torch": package_version("torch"),
        },
        "matching": {
            "method": "confidence descending, best free IoU of same class",
            "minimum_iou": match_iou,
        },
        "metrics": {
            name: summary.report() for name, summary in metrics.items()
        },
    }


def package_version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None
