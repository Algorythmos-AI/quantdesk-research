# Batch job image: nightly TCA, attribution and drift reports, and golden replays. No service, no listening port.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY requirements.txt ./
# Hash-locked: pip refuses anything not in requirements.txt. Build tools stay in this stage.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --require-hashes --no-compile -r requirements.txt \
 && find /opt/venv -type d -name tests -prune -exec rm -rf {} +

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# Security updates for the final image (Trivy gate: libzstd1 CVE-2026-124851).
RUN apt-get update && apt-get -y --no-install-recommends upgrade && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10040 --no-create-home --shell /usr/sbin/nologin qd
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY src ./src
COPY registry ./registry
ENV PATH=/opt/venv/bin:$PATH PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=UTC
USER 10040
HEALTHCHECK --interval=60s --timeout=10s --retries=3 CMD ["python", "-c", "import quantdesk_research"]
ENTRYPOINT ["python", "-m", "quantdesk_research.jobs"]
CMD ["--help"]
