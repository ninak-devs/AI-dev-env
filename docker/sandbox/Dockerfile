FROM python:3.12.7-slim-bookworm

RUN pip install --no-cache-dir pytest==8.3.3 pytest-cov==5.0.0

RUN groupadd --gid 10001 sandbox && \
    useradd --uid 10001 --gid 10001 --no-create-home sandbox

WORKDIR /workspace

RUN chown 10001:10001 /workspace

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

USER 10001:10001
