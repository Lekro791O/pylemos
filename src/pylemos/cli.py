"""Разбор аргументов командной строки и запуск сценариев проекта."""

import json
import sys
from argparse import ArgumentParser
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import NamedTemporaryFile

from environs import Env

from .datasets.voc import CLASS_NAMES
from .models import DEFAULT_CONFIDENCE_THRESHOLD


def main() -> None:
    """Запускает CLI проекта."""
    parser = ArgumentParser(
        prog="pylemos",
        description="Каркас проекта для хакатона МИФИ.",
    )
    commands = parser.add_subparsers(dest="command")
    batch = commands.add_parser(
        "batch-analyze", help="Проанализировать JPEG и PNG."
    )
    batch.add_argument("images", nargs="+", type=Path)
    batch.add_argument(
        "--annotations", type=Path, help="Сохранить PNG с рамками в каталог."
    )
    batch.add_argument("--weights", type=Path, help="Локальный файл .pt.")
    batch.add_argument(
        "--confidence",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
        help="Порог уверенности от 0 до 1.",
    )
    evaluation = commands.add_parser(
        "evaluate",
        help="Оценить детектор по размеченной выборке YOLO.",
    )
    evaluation.add_argument("--dataset", required=True, type=Path)
    evaluation.add_argument("--weights", required=True, type=Path)
    evaluation.add_argument("--data-version", required=True)
    evaluation.add_argument(
        "--split", required=True, choices=("validation", "test")
    )
    evaluation.add_argument("--classes", nargs=4, default=CLASS_NAMES)
    evaluation.add_argument(
        "--confidence", type=float, default=DEFAULT_CONFIDENCE_THRESHOLD
    )
    evaluation.add_argument("--match-iou", type=float, default=0.5)
    evaluation.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "batch-analyze":
        if not 0 <= args.confidence <= 1:
            batch.error("--confidence должен быть в диапазоне от 0 до 1.")
        Env.read_env(Path.cwd() / ".env")
        from .pipelines.batch_analysis import analyze_files

        # Сообщения инициализации Ultralytics не должны попадать в JSON.
        with redirect_stdout(sys.stderr):
            entries = analyze_files(
                args.images,
                annotations=args.annotations,
                weights=args.weights,
                confidence_threshold=args.confidence,
            )
        print(json.dumps(entries, ensure_ascii=False))
        failed = [item for item in entries if item["status"] != "ok"]
        for item in failed:
            print(
                f"{item['image']}: {item['status']}: "
                f"{item.get('error') or 'Сбой.'}",
                file=sys.stderr,
            )
        if failed:
            raise SystemExit(1)
        return
    if args.command == "evaluate":
        if not 0 <= args.confidence <= 1:
            evaluation.error("--confidence должен быть в диапазоне от 0 до 1.")
        if not 0 < args.match_iou <= 1:
            evaluation.error("--match-iou должен быть больше 0 и не больше 1.")
        if set(args.classes) != set(CLASS_NAMES):
            evaluation.error(
                "--classes должен содержать четыре целевых класса YOLO."
            )
        from .pipelines.evaluation import evaluate_detector

        try:
            with redirect_stdout(sys.stderr):
                report = evaluate_detector(
                    args.dataset,
                    args.weights,
                    data_version=args.data_version,
                    split=args.split,
                    classes=tuple(args.classes),
                    confidence=args.confidence,
                    match_iou=args.match_iou,
                )
            _write_report(args.output, report)
        except (OSError, ValueError) as error:
            evaluation.exit(1, f"Ошибка оценки: {error}\n")
        print(args.output)
        return
    print("Каркас проекта готов к запуску.")


def _write_report(path: Path, report: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=path.parent,
        mode="w",
        encoding="utf-8",
        delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
