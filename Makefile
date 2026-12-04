.DEFAULT_GOAL := help

UV ?= uv
OK = echo -e '\033[1;32m >>> OK\033[0m'

.PHONY: help setup run cli migrate test lint format format-check check

help:
	@printf '%s\n' \
		'make setup         Установить зависимости из uv.lock' \
		'make run           Запустить Django-сайт' \
		'make migrate       Применить миграции SQLite' \
		'make cli           Запустить ML CLI (ARGS="--help" для справки)' \
		'make test          Запустить тесты' \
		'make lint          Проверить код Ruff и mypy' \
		'make format        Отформатировать Python-код' \
		'make format-check  Проверить форматирование' \
		'make check         Проверить форматирование, код и тесты'

setup:
	$(UV) sync --locked --group prod --group lint
	@${OK}

run:
	$(UV) run --locked python src/manage.py runserver $(ARGS)

migrate:
	$(UV) run --locked python src/manage.py migrate

cli:
	$(UV) run --locked pylemos $(ARGS)
	@${OK}

test:
	$(UV) run --locked python src/manage.py test

lint:
	$(UV) run --locked --group lint ruff check
	$(UV) run --locked --group lint mypy src tests

format:
	$(UV) run --locked --group lint ruff format
	@${OK}

format-check:
	$(UV) run --locked --group lint ruff format --check

check: format-check lint test
	@${OK}
