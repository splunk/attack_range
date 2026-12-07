"""Require the API key stored by `attack-range init`."""

import hmac

from flask import request

from attack_range_infrastructure.storage import AttackRangeHome, UserConfigError
from attack_range_infrastructure.storage.user_config import stored_api_key

API_KEY_HEADER = "X-API-Key"


def authenticate() -> tuple[dict[str, str], int] | tuple[str, int] | None:
    """Reject a request whose `X-API-Key` is not the key in `config.yaml`.

    The OpenAPI document and Elements UI stay open. Browser preflight is answered
    here so the web console can send the API key header.
    """
    if request.method == "OPTIONS":
        return "", 204
    if request.path == "/openapi" or request.path.startswith("/openapi/"):
        return None
    if request.path == "/user/login":
        return None
    home = AttackRangeHome()
    try:
        expected = stored_api_key(home)
    except UserConfigError as error:
        return {"error": str(error)}, 500
    provided = request.headers.get(API_KEY_HEADER, "")
    if not expected:
        return {"error": f"No API key in {home.config_file}. Run attack-range init."}, 401
    if not provided or not hmac.compare_digest(provided, expected):
        return {"error": "Invalid API key."}, 401
    return None
