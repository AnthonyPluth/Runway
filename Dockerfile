# Runway: personal finance, forecasting and investments.

# The images it builds from are pinned by digest (the tag is for reading); Dependabot moves the digests weekly.

# 1. Install the dependencies (pyproject.toml / poetry.lock) into a virtualenv with Poetry. The virtualenv gets no pip:
#    Runway never installs anything at run time, and pip's bundled libraries only add to what the image scan flags.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS deps
ENV PIP_NO_CACHE_DIR=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_VIRTUALENVS_OPTIONS_NO_PIP=true \
    POETRY_NO_INTERACTION=1
RUN pip install "poetry==2.5.1"
WORKDIR /app
COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root --no-ansi

# 2. Build the web app (frontend/) into runway/static/app. It's plain files, so it's built once on the build machine
#    whatever the image's architecture.
FROM --platform=$BUILDPLATFORM node:26-slim@sha256:e6bedef217677b276c591795e169840edd9096dbf13f29df8ef8d1856b8820bc AS web
WORKDIR /web/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 3. The Infisical CLI (one static program, about 120 MB), which with_secrets.py runs to fetch Runway's secrets when an
#    Infisical credential is mounted. Without one it is never run.
FROM infisical/cli:0.46.4@sha256:345abdf77117224805fea9e229ee503132921297c1b498d940f65f38c041ac02 AS infisical

# 4. The image itself: Python, that virtualenv, Runway and the CLI, without Poetry or pip.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

LABEL org.opencontainers.image.source="https://github.com/AnthonyPluth/Runway" \
      org.opencontainers.image.description="Runway: personal finance, forecasting and investments"

# Set by the release workflow (v1.2.3); shown in Settings.
ARG VERSION=dev

ENV RUNWAY_VERSION=$VERSION \
    PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RUNWAY_DATA=/data \
    RUNWAY_HOST=0.0.0.0 \
    RUNWAY_PORT=8765 \
    TZ=America/New_York

# Debian's security fixes that came out after the base image was built (OpenSSL's, most often), and no pip: nothing
# runs it, and the libraries it bundles (msgpack, setuptools) are flagged by the image scan. ensurepip's copy goes too.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall --yes --no-cache-dir --root-user-action=ignore pip \
 && rm -rf /usr/local/lib/python3.*/ensurepip/_bundled

# Run as an ordinary user; your database lives in /data (mount a folder or volume there).
RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin runway \
 && mkdir -p /data && chown runway:runway /data

COPY --from=infisical /bin/infisical /usr/local/bin/infisical

# The code stays owned by root, so it's read-only for the user it runs as; the app writes only to /data.
WORKDIR /app
COPY --from=deps /app/.venv ./.venv
COPY run.py with_secrets.py alembic.ini ./
COPY runway ./runway
COPY --from=web /web/runway/static/app ./runway/static/app

USER runway
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('RUNWAY_PORT', '8765'), timeout=4)" || exit 1

# Runs the command as it is, unless an Infisical credential is mounted at /run/secrets/infisical: then it fetches the
# secrets first and becomes the command, with them in its environment (docs: Install with Docker, "Secrets from Infisical").
ENTRYPOINT ["python", "/app/with_secrets.py"]
CMD ["python", "run.py"]
