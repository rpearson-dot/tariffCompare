# syntax=docker/dockerfile:1
#
# Two stages: dependencies come from the hash-locked requirements.lock into a virtualenv, and only that and the application
# are copied into the final image (no pip, no build tools, no caches). CI passes BASE_IMAGE as python@sha256:<digest> so each
# release is built on one exact base image; the default tag is for local builds.
ARG BASE_IMAGE=python:3.14-slim

FROM ${BASE_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.lock /tmp/requirements.lock
RUN /opt/venv/bin/pip install --require-hashes --no-deps -r /tmp/requirements.lock \
 && /opt/venv/bin/pip uninstall -y -q pip

FROM ${BASE_IMAGE}
ARG VERSION=dev
ARG COMMIT=unknown
ARG SOURCE_URL=https://github.com/rpearson-dot/tariffCompare
LABEL org.opencontainers.image.title="tariffcompare" \
      org.opencontainers.image.description="Tariff Compare: Don't pay an Axolotl. Gas and electricity tariffs compared on real use." \
      org.opencontainers.image.source="${SOURCE_URL}" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TC_VERSION=${VERSION} \
    TC_DATA_DIR=/data

COPY --from=build /opt/venv /opt/venv

# Nothing runs pip in the running image, so it goes (with the copies bundled inside ensurepip that scanners report)
RUN /usr/local/bin/python -m pip uninstall -y -q pip \
 && rm -rf "$(/usr/local/bin/python -c 'import ensurepip, os; print(os.path.dirname(ensurepip.__file__))')/_bundled"

# Security fixes published since the base image was built (a fixable finding fails the release scan)
RUN apt-get update && apt-get -y upgrade && apt-get clean && rm -rf /var/lib/apt/lists/*

# Unprivileged, no home, no shell. Unraid's template runs it as nobody (99:100) so the appdata folder is writable;
# anywhere else the data folder must be writable by uid 10001.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin tc \
 && mkdir /data && chown 10001:10001 /data

WORKDIR /srv
COPY app ./app
COPY CHANGELOG.md ./

USER 10001:10001
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-access-log"]
