"""Метрики детекций при фиксированных порогах уверенности и IoU."""

from dataclasses import dataclass

from pylemos.datasets.yolo import Box
from pylemos.models import Detection


def intersection_over_union(a: Box, b: Box) -> float:
    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1])
    )
    union = (
        (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - overlap
    )
    return overlap / union if union else 0.0


@dataclass
class ClassMetrics:
    images: int = 0
    labels: int = 0
    detections: int = 0
    matches: int = 0
    matched_iou: float = 0
    count_error: int = 0

    def add(
        self,
        predictions: list[Detection],
        boxes: list[Box],
        threshold: float,
    ) -> None:
        self.images += 1
        self.labels += len(boxes)
        self.detections += len(predictions)
        self.count_error += abs(len(predictions) - len(boxes))
        free = dict(enumerate(boxes))
        for item in sorted(
            predictions, key=lambda detection: -detection.confidence
        ):
            if not free:
                break
            best, overlap = max(
                (
                    (index, intersection_over_union(item.box_xyxy, box))
                    for index, box in free.items()
                ),
                key=lambda match: match[1],
            )
            if overlap >= threshold:
                del free[best]
                self.matches += 1
                self.matched_iou += overlap

    def report(self) -> dict[str, int | float | None]:
        return {
            "ground_truth": self.labels,
            "detections": self.detections,
            "true_positives": self.matches,
            "precision": self.matches / self.detections
            if self.detections
            else None,
            "recall": self.matches / self.labels if self.labels else None,
            "mean_matched_iou": self.matched_iou / self.matches
            if self.matches
            else None,
            "count_mae": self.count_error / self.images
            if self.images
            else None,
        }
