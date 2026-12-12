FROM python:3.12.7-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app

RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY app /app/app
COPY requirements.txt /app/requirements.txt
COPY run.sh /app/run.sh
COPY healthcheck.sh /app/healthcheck.sh
RUN chmod +x /app/run.sh /app/healthcheck.sh && mkdir -p /data && chown -R 10001:10001 /app /data

USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["python", "-c", "import os; os.kill(1, 0)"]
ENTRYPOINT ["/app/run.sh"]
CMD ["web"]
