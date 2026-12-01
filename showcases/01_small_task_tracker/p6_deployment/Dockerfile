FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TODO_DB_PATH=/tmp/todo.db

RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.sh healthcheck.sh ./
RUN chmod 0755 /app/run.sh /app/healthcheck.sh && chown -R 10001:10001 /app

USER 10001:10001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD /bin/sh /app/healthcheck.sh

ENTRYPOINT /bin/sh /app/run.sh
