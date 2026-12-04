"""Разбор аргументов командной строки и запуск сценариев проекта."""

from argparse import ArgumentParser


def main() -> None:
    """Запускает CLI проекта."""
    parser = ArgumentParser(
        prog="pylemos",
        description="Каркас проекта для хакатона МИФИ.",
    )
    parser.parse_args()
    print("Каркас проекта готов к запуску.")
