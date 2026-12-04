"""Разбор аргументов командной строки и запуск сценариев проекта."""

import json
from argparse import ArgumentParser
from pathlib import Path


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
    args = parser.parse_args()
    if args.command == "batch-analyze":
        from .pipelines.batch_analysis import analyze_files

        print(json.dumps(analyze_files(args.images), ensure_ascii=False))
        return
    print("Каркас проекта готов к запуску.")
