# Venom XNG — SearXNG fork with symbiote theme + chat/auth service.
# Two stages, mirroring the official searxng container build:
#   builder: installs all python deps (searxng + venom extras) with uv
#   dist:    searxng/base:searxng + code + venv, single entrypoint runs both services

FROM docker.io/searxng/base:searxng-builder AS builder

COPY ./requirements.txt ./requirements-server.txt ./requirements-venom.txt ./

ENV UV_NO_MANAGED_PYTHON="true"

RUN set -eux -o pipefail; \
    uv venv; \
    uv pip install \
      --requirements ./requirements.txt \
      --requirements ./requirements-server.txt \
      --requirements ./requirements-venom.txt; \
    uv cache prune --ci; \
    find ./.venv/lib/ -type f -name "*.pyc" -delete

COPY ./searx/ ./searx/
RUN printf '%s\n' 'VERSION_STRING = "venom-xng"' 'VERSION_TAG = "venom-xng"' 'DOCKER_TAG = "venom-xng"' 'GIT_URL = "https://github.com/Mkjyyym/venom-xng"' 'GIT_BRANCH = "main"' > ./searx/version_frozen.py
COPY ./chat/ ./chat/

RUN python -m compileall -q -f -j 0 ./searx/ ./chat/

FROM docker.io/searxng/base:searxng AS dist

COPY --chown=977:977 --from=builder /usr/local/searxng/.venv/ ./.venv/
COPY --chown=977:977 --from=builder /usr/local/searxng/searx/ ./searx/
COPY --chown=977:977 --from=builder /usr/local/searxng/chat/ ./chat/
COPY --chown=977:977 ./container/ ./

ARG CREATED="0001-01-01T00:00:00Z"

LABEL org.opencontainers.image.title="Venom XNG" \
    org.opencontainers.image.description="SearXNG metasearch with a Venom theme, public/private group chat and email-code auth. Ready for Railway." \
    org.opencontainers.image.licenses="AGPL-3.0-or-later" \
    org.opencontainers.image.created="$CREATED"

# Extended from the official searxng image envs:
ENV __SEARXNG_VERSION="venom-xng" \
    __SEARXNG_SETTINGS_PATH="$__SEARXNG_CONFIG_PATH/settings.yml" \
    GRANIAN_HOST="127.0.0.1" \
    GRANIAN_PORT="9080" \
    GRANIAN_INTERFACE="wsgi" \
    GRANIAN_WEBSOCKETS="false" \
    GRANIAN_BLOCKING_THREADS="8" \
    GRANIAN_WORKERS_KILL_TIMEOUT="30s" \
    GRANIAN_BLOCKING_THREADS_IDLE_TIMEOUT="5m" \
    SEARXNG_UPSTREAM="http://127.0.0.1:9080" \
    VENOM_DATA_DIR="/data"


EXPOSE 8000

ENTRYPOINT ["/usr/local/searxng/venom-entrypoint.sh"]
