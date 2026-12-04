"""Разбор аргументов командной строки и запуск сценариев проекта."""

import json
import sys
from argparse import ArgumentParser
from contextlib import redirect_stdout
from pathlib import Path

from environs import Env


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
    args = parser.parse_args()
    if args.command == "batch-analyze":
        Env.read_env(Path.cwd() / ".env")
        from .pipelines.batch_analysis import analyze_files

        # Сообщения инициализации Ultralytics не должны попадать в JSON.
        with redirect_stdout(sys.stderr):
            entries = analyze_files(args.images, annotations=args.annotations)
        print(json.dumps(entries, ensure_ascii=False))
        return
    print("Каркас проекта готов к запуску.")
