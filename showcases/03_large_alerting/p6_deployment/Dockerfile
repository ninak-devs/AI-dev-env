FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data \
 && chown app:app /data

COPY --chown=app:app app ./app
COPY --chown=app:app run.sh /app/run.sh
COPY --chown=app:app healthcheck.sh /app/healthcheck.sh

RUN chmod +x /app/run.sh /app/healthcheck.sh

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["/app/healthcheck.sh"]

CMD ["/app/run.sh"]
