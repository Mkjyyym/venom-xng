"""Reverse proxy to the local SearXNG (granian) instance.

The chat service is the single public entrypoint on Railway: it serves
/chat, /login, /register and /api/* itself and forwards everything else
( /, /search, /static, /preferences, ... ) to SearXNG.
"""
import httpx
from flask import request, Response, stream_with_context

from . import config

_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=30.0),
            follow_redirects=False,
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
        )
    return _client


HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade",
}


def _build_target_url() -> str:
    return config.SEARXNG_UPSTREAM + request.full_path


def _build_request_headers() -> dict:
    headers = {}
    for key, value in request.headers.items():
        lk = key.lower()
        if lk in HOP_BY_HOP or lk == "host" or lk == "content-length":
            continue
        headers[key] = value
    headers["Host"] = config.SEARXNG_UPSTREAM.split("://", 1)[-1]
    headers["X-Forwarded-For"] = request.headers.get("X-Forwarded-For", request.remote_addr or "")
    proto = request.headers.get("X-Forwarded-Proto") or request.scheme
    headers["X-Forwarded-Proto"] = proto
    return headers


def _response_headers(upstream: httpx.Response) -> dict:
    headers = {}
    for key, value in upstream.headers.items():
        lk = key.lower()
        if lk in HOP_BY_HOP or lk in ("content-encoding", "content-length", "server", "date"):
            continue
        headers[key] = value
    return headers


def proxy_to_searxng() -> Response:
    """Forward the current request to SearXNG and stream the response back."""
    target = _build_target_url()
    headers = _build_request_headers()
    body = request.get_data() if request.method in ("POST", "PUT", "PATCH", "DELETE") else None

    req = client().build_request(
        request.method, target, headers=headers, content=body,
        params=None, cookies=None,
    )
    try:
        upstream = client().send(req, stream=True)
    except httpx.HTTPError:
        return Response(
            "Venom XNG: search backend unavailable — محرك البحث غير متاح حالياً",
            status=502, content_type="text/plain; charset=utf-8",
        )

    return Response(
        stream_with_context(upstream.iter_raw()),
        status=upstream.status_code,
        headers=_response_headers(upstream),
        direct_passthrough=True,
    )
