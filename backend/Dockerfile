# syntax=docker/dockerfile:1
# Build context is the repo root, so the paths below start with backend/ and frontend/.
# The page builds on the build machine's own processor: its output is static files, the same for
# any processor, and under the emulation of an image built for another one the type check alone
# takes minutes.
FROM --platform=$BUILDPLATFORM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
# The build the landing page names, from scripts/lib/build-info.sh through docker-compose.yml; the
# context leaves out .git, so the page cannot read it here. Kept below the dependency layer, since
# the values change with every commit.
ARG APP_VERSION
ARG APP_COMMIT_DATE
RUN npm run build

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --system --no-create-home --shell /usr/sbin/nologin agent
WORKDIR /app
# The pinned lockfile installs first so source edits reuse the dependency layer; it is mounted, not
# copied, so it never lands in the image.
RUN --mount=type=bind,source=backend/requirements.txt,target=/tmp/requirements.txt \
    --mount=type=cache,target=/root/.cache/pip \
    pip install -r /tmp/requirements.txt
COPY backend/pyproject.toml /build/
COPY backend/src /build/src
RUN pip install --no-cache-dir --no-deps /build && rm -rf /build
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY --from=frontend /frontend/dist ./frontend
ENV AGENT_FRONTEND_DIST=/app/frontend
USER agent
CMD ["sh", "-c", "exec uvicorn loan_agent.platform.app:create_app --factory --host 0.0.0.0 \
     --port ${AGENT_PORT:?set AGENT_PORT} --timeout-graceful-shutdown 5"]
