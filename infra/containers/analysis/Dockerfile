# Annual insights analysis service (ai-data/analysis/annual_plan, FR-E4-01). One process: the HTTP server the
# backend calls for GET /api/v1/annual-insights. Build with infra/scripts/build_analysis.py (it runs the tests and
# stages the context). No secrets or state are baked in: the service key comes from a Secret at run time.
ARG PYTHON_IMAGE=python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
FROM ${PYTHON_IMAGE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/analysis:/app/a2a HOME=/tmp ANONYMIZED_TELEMETRY=False
WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=10001:10001 analysis/ /app/analysis/
COPY --chown=10001:10001 a2a/ /app/a2a/
USER 10001:10001
EXPOSE 8087
ENTRYPOINT ["python", "-m", "annual_plan.insights_service"]
