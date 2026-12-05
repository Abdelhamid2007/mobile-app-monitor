# The website monitor as a service: checks every minute, history in /data, status page in /data/status.
#   docker compose up -d        (see docker-compose.yml and docs/fr/monitoring.md)
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ENV TZ=Africa/Casablanca PYTHONUNBUFFERED=1
WORKDIR /app
COPY monitor/ monitor/
RUN useradd --create-home --uid 10001 monitor && mkdir -p /data && chown monitor /data
USER monitor
VOLUME ["/data"]
ENTRYPOINT ["python3", "-m", "monitor"]
CMD ["run", "--config", "/data/monitors.json", "--db", "/data/monitor.db", "--status-page", "/data/status/index.html"]
