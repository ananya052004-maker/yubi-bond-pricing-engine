IMAGE := bondengine:latest

.PHONY: run test lint bench validate api sync clean check-submission-wordcount

run:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

check-submission-wordcount:
	@words=$$(wc -w < SUBMISSION.md); \
	echo "SUBMISSION.md: $$words words (limit 800)"; \
	if [ "$$words" -gt 800 ]; then \
		echo "SUBMISSION.md exceeds the 800-word limit"; exit 1; \
	fi

sync:
	uv sync --locked --all-groups

test: sync
	uv run pytest

lint: sync check-submission-wordcount
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy src

bench: sync
	uv run python -m bondengine.cli bench

validate: sync
	uv run python bench/validation_report.py

api: sync
	uv run uvicorn bondengine.api.app:app --reload

clean:
	rm -rf .venv .pytest_cache .mypy_cache .ruff_cache
