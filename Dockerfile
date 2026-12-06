# The web application (client space + owner dashboard) and the command-line monitor.
#   docker compose up -d                      web application on port 8000 (docs/fr/application-web.md)
#   docker compose --profile fichier up -d    monitor driven by monitors.json (docs/fr/monitoring.md)
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates openssl \
    && rm -rf /var/lib/apt/lists/*
ENV TZ=Africa/Casablanca PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
# Website journeys need a browser: docker compose build --build-arg WITH_JOURNEYS=1 (about 500 MB more)
ARG WITH_JOURNEYS=0
RUN if [ "$WITH_JOURNEYS" = "1" ]; then pip install --no-cache-dir playwright==1.58.0 \
    && python3 -m playwright install --with-deps chromium && chmod -R a+rX /opt/browsers; fi
WORKDIR /app
COPY monitor/ monitor/
COPY webapp/ webapp/
COPY logictests/ logictests/
COPY sdk/ sdk/
COPY personas.json ./
RUN useradd --create-home --uid 10001 monitor && mkdir -p /data && chown monitor /data
USER monitor
VOLUME ["/data"]
ENTRYPOINT ["python3", "-m", "monitor"]
CMD ["run", "--config", "/data/monitors.json", "--db", "/data/monitor.db", "--status-page", "/data/status/index.html"]
