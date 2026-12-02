# AX (ai-data/a2a) runtime image. One image, one process per container:
#   docker run cellsure-ax:local gateway|mcp-agent|mcp-intranet|notify-mcp|planner-agent|dept-agent|notify-relay|proposal-events|run-worker|pseudonym-build
# Build with infra/scripts/build_a2a.py (it runs the unit tests and stages the context). Secrets and state are
# never baked in: values come from the environment, files under /app/var from a volume.
ARG PYTHON_IMAGE=python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
FROM ${PYTHON_IMAGE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt requirements-analysis.txt /app/
RUN pip install --no-cache-dir -r requirements.txt -r requirements-analysis.txt
COPY --chown=10001:10001 cellsure_ax/ /app/cellsure_ax/
# CELL-191: analysis QnA modules for the run-worker bridge (cellsure_ax/qna_bridge.py). Tests, mock data, evals excluded.
COPY --chown=10001:10001 analysis/ /app/analysis/
ENV AX_ANALYSIS_PATH=/app/analysis
COPY container/ /opt/ax/
RUN install -d -o 10001 -g 10001 /app/var
USER 10001:10001
# Kubernetes uses exec probes with explicit URLs. For plain `docker run`, pass -e AX_HEALTH_URL=http://127.0.0.1:<port>/healthz.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 CMD ["python", "/opt/ax/healthcheck.py"]
ENTRYPOINT ["python", "/opt/ax/entrypoint.py"]
