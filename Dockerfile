# The hosted settings page (docs/HOSTED_SETTINGS.md): the same app/web page, saving to your private config repo
# through GitHub, behind "Sign in with GitHub". It never talks to the Pi; the Pi pulls from the config repo.
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY config.example.toml .
RUN useradd --create-home eink && mkdir -p assets/advent && chown -R eink /app/assets
USER eink
ENV EINK_HOSTED=1 PYTHONUNBUFFERED=1 EINK_CONFIG=/app/config.example.toml
EXPOSE 8080
CMD ["python", "-m", "app.web.server"]
