# Chicago Air Quality Explorer - Dash + Mantine app served by gunicorn.
# The start command lives here (not in the host's dashboard), so reverting the code reverts the deploy too.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8050

RUN groupadd -r appuser && useradd -r -g appuser appuser

WORKDIR /app

COPY requirements-app.txt ./
RUN pip install -r requirements-app.txt

COPY aqi.py ./
COPY aqcore/ aqcore/
COPY dash_app/ dash_app/
COPY scripts/build_assets.py scripts/
COPY data/clean/ data/clean/

# Pre-build the simplified map geometry so a cold start does not have to compute it.
RUN python scripts/build_assets.py && chown -R appuser:appuser /app

USER appuser

EXPOSE 8050

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8050\")}/healthz', timeout=4)"

# One worker (512 MB free tier) with threads; no --preload (one worker gains nothing and it costs memory).
CMD ["sh", "-c", "exec gunicorn dash_app.wsgi:server --bind 0.0.0.0:${PORT} --workers 1 --worker-class gthread --threads 4 --timeout 120 --no-control-socket --access-logfile -"]
