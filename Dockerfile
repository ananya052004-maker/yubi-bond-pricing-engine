# syntax=docker/dockerfile:1
#
# Verified before submission: `docker build --no-cache` completes in ~22s
# and `docker run --rm bondengine:latest demo` runs the CLI demo
# correctly (see docs/AI_AUDIT.md, Phase 11). The `--no-editable` flag
# below fixes a real bug caught by this verification (an editable install
# would have referenced the builder stage's /build/src, which doesn't
# exist in the runtime image).
#
FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c AS builder

# Pin uv itself (matches the version used to create uv.lock).
COPY --from=ghcr.io/astral-sh/uv:0.9.5@sha256:f459f6f73a8c4ef5d69f4e6fbbdb8af751d6fa40ec34b39a1ab469acd6e289b7 /uv /usr/local/bin/uv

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


FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c AS runtime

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
