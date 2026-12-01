# Deployment Guide

## 1. Prerequisites
- Python 3.13
- The committed `data/clean/` files (or regenerate them with `python run_pipeline.py`).

## 2. Run locally

```bash
pip install -r requirements.txt
python -m dash_app                      # http://127.0.0.1:8050  (DASH_DEBUG=1 by default)
```

Environment variables: `PORT` (8050), `HOST` (127.0.0.1), `DASH_DEBUG` (`1` turns on Dash dev tools), `AQ_DATA_ROOT` (folder that contains `data/clean/`; defaults to the repo root).

Optional: `python scripts/build_assets.py` pre-builds the simplified map geometry. Without it, the app builds it in memory at startup.

## 3. Docker

```bash
docker build -t chicago-air-quality .
docker run --rm -p 8050:8050 chicago-air-quality
```

The image installs only `requirements-app.txt` (pinned) and copies only the app, `aqcore/`, `aqi.py` and `data/clean/`; `.dockerignore` keeps secrets, raw data, notebooks and tests out. During the build it runs `scripts/build_assets.py` so a cold start doesn't spend time simplifying geometry. It runs as a non-root user, with:

```
gunicorn dash_app.wsgi:server --workers 1 --worker-class gthread --threads 4 --timeout 120
```

It uses one worker because the free tier has 512 MB. Threads handle concurrency, and `--preload` is deliberately off.

## 4. Render

The start command lives in the **Dockerfile**, so reverting the code also reverts the deploy.

1. **Runtime must be Docker.** In the Render dashboard → service → Settings, check that the runtime is *Docker*. If the service was created as a native Python service with a `streamlit run …` start command, switch it to Docker or create a new Docker web service from the repo. Otherwise Render would keep running the old start command.
2. **Health check path:** Settings → Health Check Path → `/healthz`. It answers without touching the data.
3. **Port:** Render sets `$PORT`, and the container binds to it automatically.
4. **Compression:** Render's proxy already compresses responses (Brotli/gzip). To confirm: `curl -sI -H "Accept-Encoding: br, gzip" https://<your-app>.onrender.com/_dash-layout`.

### Keeping the free tier awake (for demos)

Free services sleep after about 15 minutes idle; the first visit after that waits 30–60 s for the container to start. To keep it awake:

1. Create a free monitor at an uptime-monitoring service (for example UptimeRobot or cron-job.org).
2. Type: HTTP(s). URL: `https://<your-app>.onrender.com/healthz`. Interval: **10 minutes** (anything under 15 works).
3. That's all; `/healthz` is designed to be cheap.

Budget note: Render's free tier includes 750 instance-hours per month across all free services. One always-awake service uses about 720–744 hours, so only **one** free service can be kept awake this way. If Render's free-tier rules change, the dependable alternative is the Starter plan, which is always on.

## 5. Reverting to the Streamlit version

The last Streamlit-only commit is tagged `streamlit-final`.

- **Fastest:** Render dashboard → *Manual Deploy* → pick an earlier deploy (*Rollback*).
- **In git:** revert the merge commit of the Dash migration (`git revert -m 1 <merge-sha>`) and push; or deploy the tag (`git checkout streamlit-final`). Because the Dockerfile carries the start command, the Streamlit image starts as before. If you also changed the health check path to `/healthz`, set it back to `/_stcore/health` (or clear it) when running the Streamlit image.

## 6. Data freshness (GitHub Actions)

`.github/workflows/update_data.yml` runs daily, pulls the latest Socrata data and commits `data/clean/`. Each commit triggers a redeploy, which restarts the app with the new data; the header's "Data through …" shows the newest date.
- **Manual trigger:** the "Actions" tab in GitHub.
- **Secrets:** `SOCRATA_APP_TOKEN`, `SOCRATA_API_KEY_ID` and `SOCRATA_API_KEY_SECRET` as repository secrets.
- **Credential check:** the job's first step, "Check Socrata credentials", prints a fingerprint of each credential and tests it with a 1-row request. Compare the fingerprints with `python scripts/check_socrata_auth.py` run locally. A rejected credential shows as a warning on the run; the pipeline then continues with what still works.

## 7. Secrets
- **Local:** `SOCRATA_APP_TOKEN`, `SOCRATA_API_KEY_ID` and `SOCRATA_API_KEY_SECRET` in `.env` (optional: `EPA_API_EMAIL`, `EPA_API_KEY`). See `.env.example` for which is which; `SOCRATA_APP_SECRET` is no longer used.
- **GitHub Actions:** the same keys as repository secrets (Settings → Secrets and variables → Actions).
- The web app itself needs no secrets.

## 8. Reverse proxy (self-hosting)
Put a reverse proxy (Nginx, Caddy, Traefik) in front of port 8050 for HTTPS and your domain. Enable gzip/Brotli for `application/json` there; Render does this for you.
