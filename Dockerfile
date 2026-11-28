# Batch job image: nightly TCA, attribution and drift reports, and golden replays. No service, no listening port.
FROM python:3.12-slim AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY requirements.txt ./
# Hash-locked: pip refuses anything not in requirements.txt. Build tools stay in this stage.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --require-hashes --no-compile -r requirements.txt \
 && find /opt/venv -type d -name tests -prune -exec rm -rf {} +

FROM python:3.12-slim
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
