FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    SEA_BATTLE_DB=/data/game.db

RUN groupadd --gid 10001 appgroup \
 && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin appuser

WORKDIR /app

COPY requirements.txt ./
COPY app ./app

RUN mkdir -p /data && chown 10001:10001 /data

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('SEA_BATTLE_PORT','8000')+'/', timeout=3).read(1)"]

CMD ["python", "-m", "app.cli"]
