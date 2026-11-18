FROM python:3.14-slim-bookworm@sha256:1faf2343e747208b2a36e5f2b5ff908ec3b2d0078a6a7bfe73b535698fe83909
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --chown=10001:10001 deployment_check.py ops_watch.py /app/
USER 10001:10001
ENTRYPOINT ["python", "/app/ops_watch.py"]
