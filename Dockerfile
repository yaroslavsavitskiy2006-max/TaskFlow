FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home taskflow
COPY src/ src/
COPY migrations/ migrations/
COPY docker/start.sh /app/start.sh
ENTRYPOINT ["/bin/sh", "/app/start.sh"]

FROM base AS checks
COPY requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt && chown taskflow /app
COPY tests/ tests/
USER taskflow
ENV TASKFLOW_TEST_LOCAL=1
CMD ["python", "-m", "pytest", "-q", "--cov=src", "--cov-report=term-missing", "--cov-fail-under=80"]

FROM base AS runtime
USER taskflow
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "src.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers", "--log-level", "error", "--timeout-graceful-shutdown", "25"]
