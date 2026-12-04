# syntax=docker/dockerfile:1
#
# IMPORTANT, read before the first real build: this Dockerfile has never
# been built or run (Docker is unavailable on the machine that wrote it -
# see docs/DECISIONS.md, Phase 0, and docs/AI_AUDIT.md, Phase 11). The
# `--no-editable` flag below fixes a real bug found by static review
# (an editable install would reference the builder stage's /build/src,
# which doesn't exist in the runtime image), but that fix itself is
# unverified. Build this and confirm `docker run --rm bondengine:latest`
# actually runs the demo before relying on it.
#
# TODO-VERIFY: pinned by tag only (python:3.12.12-slim-bookworm). Once
# Docker is available, pull this tag once and re-pin to its @sha256
# digest (see docs/DECISIONS.md).

FROM python:3.12.12-slim-bookworm AS builder

# Pin uv itself (matches the version used to create uv.lock).
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /build

# Install dependencies first (cache layer independent of source changes).
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-dev

# Now install the project itself. --no-editable: an editable install
# would leave /opt/venv referencing this build stage's /build/src, which
# does not exist in the runtime stage below - only /opt/venv is copied
# across, so the install must be fully self-contained within it.
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable


FROM python:3.12.12-slim-bookworm AS runtime

RUN groupadd --gid 1000 bondengine \
    && useradd --uid 1000 --gid bondengine --create-home --shell /usr/sbin/nologin bondengine

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --from=builder /opt/venv /opt/venv
COPY --chown=bondengine:bondengine data/ /app/data/
WORKDIR /app

USER bondengine

ENTRYPOINT ["python", "-m", "bondengine.cli"]
CMD ["demo"]
