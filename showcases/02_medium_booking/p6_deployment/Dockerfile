FROM python:3.12.7-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PORT=8000 \
    DB_PATH=/data/bookings.sqlite3

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data \
    && chown 10001:10001 /data

WORKDIR /app
COPY app /app/app

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import os,sys,urllib.request; port=os.environ.get('PORT','8000'); r=urllib.request.urlopen('http://127.0.0.1:'+port+'/health', timeout=3); sys.exit(0 if r.status==200 else 1)"

CMD ["python3", "-m", "app"]
