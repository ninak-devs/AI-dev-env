FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8000
ENV BOOKING_DB_PATH=/data/booking.db

RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app && mkdir -p /app /data && chown -R app:app /app /data

WORKDIR /app

COPY --chown=app:app app ./app
COPY --chown=app:app README.md requirements.txt ./

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 CMD ["python3", "-c", "import os,urllib.request,sys; p=os.environ.get('PORT','8000'); r=urllib.request.urlopen('http://127.0.0.1:'+p+'/health', timeout=3); b=r.read().decode('utf-8','replace'); sys.exit(0 if r.status==200 and 'status' in b and 'ok' in b else 1)"]

CMD ["python3", "-m", "app.cli"]
