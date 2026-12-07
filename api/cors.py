"""CORS for the separated web console.

The Vite server proxies `/api` during development. A browser that calls this
API directly is allowed from localhost, or from an origin listed in
`ATTACK_RANGE_CORS_ORIGINS` (comma-separated).
"""

import os
from urllib.parse import urlparse

from flask import request

_LOCAL_HOSTS = {"localhost", "127.0.0.1"}


def apply_cors(response):
    """Add CORS headers when the request origin is allowed to use the console."""
    origin = request.headers.get("Origin", "")
    if origin and _allowed(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        response.headers["Access-Control-Max-Age"] = "600"
    return response


def _allowed(origin: str) -> bool:
    configured = {
        item.strip()
        for item in os.environ.get("ATTACK_RANGE_CORS_ORIGINS", "").split(",")
        if item.strip()
    }
    if origin in configured:
        return True
    parsed = urlparse(origin)
    return parsed.scheme == "http" and parsed.hostname in _LOCAL_HOSTS
