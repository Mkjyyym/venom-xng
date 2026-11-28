#!/bin/sh
# Venom XNG entrypoint: prepare settings, start SearXNG (granian, internal),
# then exec the chat/auth service (gunicorn) as the public entrypoint.
set -u

SEARXNG_DIR="/usr/local/searxng"
VENV_BIN="$SEARXNG_DIR/.venv/bin"

check_file() {
    if [ ! -f "$1" ]; then
        cat <<EOF
!!!
!!! ERROR
!!! "$1" is not a valid file, exiting...
!!!
EOF
        exit 1
    fi
}

# ---------- settings bootstrap (same mechanism as the official image) ----------
setup_settings() {
    template_settings="$SEARXNG_DIR/settings.template.yml"
    target_settings="$__SEARXNG_CONFIG_PATH/settings.yml"

    if [ ! -f "$target_settings" ]; then
        cat <<EOF
...
... INFORMATION
... "$target_settings" does not exist, creating from template...
...
EOF
        cp -pfT "$template_settings" "$target_settings"
        sed -i "s/ultrasecretkey/$(head -c 24 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9')/g" "$target_settings"
    fi
    check_file "$target_settings"

    # optional: Railway custom domain for correct RSS/opensearch absolute URLs
    if [ -n "${SEARXNG_BASE_URL:-}" ]; then
        sed -i "s|^base_url: .*|base_url: \"$SEARXNG_BASE_URL\"|" "$target_settings"
    fi
}

cat <<EOF
Venom XNG — symbiote metasearch + chat
EOF

mkdir -p "$__SEARXNG_DATA_PATH" "${VENOM_DATA_DIR:-/data}"
setup_settings

# ---------- SearXNG (granian, internal only) ----------
cd "$SEARXNG_DIR"
"$VENV_BIN/granian" searx.webapp:app &
GRANIAN_PID=$!

# give the search backend a moment, then hand over to the public service
sleep 1

if ! kill -0 "$GRANIAN_PID" 2>/dev/null; then
    cat <<EOF
!!!
!!! WARNING
!!! SearXNG (granian) did not stay up — check /etc/searxng/settings.yml
!!! The chat service will still start; /health reports degraded state.
!!!
EOF
fi

# ---------- Venom chat/auth (public entrypoint on \$PORT) ----------
VENOM_PORT="${PORT:-8000}"

exec "$VENV_BIN/gunicorn" chat.server:app \
    --worker-class gthread \
    --workers 1 \
    --threads 256 \
    --timeout 0 \
    --graceful-timeout 10 \
    --keep-alive 5 \
    --log-level info \
    --access-logfile - \
    --bind "0.0.0.0:${VENOM_PORT}"
