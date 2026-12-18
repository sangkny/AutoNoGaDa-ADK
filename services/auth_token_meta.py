"""Derive OAuth2-compatible expiry metadata from an issued JWT.

Does not invent expiry — reads ``iat``/``exp`` from the token just created.
Never logs token values.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def expiry_from_access_token(access_token: str) -> dict[str, Any]:
    """Return expires_in (seconds) and expires_at (ISO-8601 UTC) from JWT claims."""
    from auth.jwt_handler import verify_token_payload

    payload = verify_token_payload(access_token)
    exp = payload.get("exp")
    iat = payload.get("iat")
    if exp is None:
        return {
            "expires_in": None,
            "expires_at": None,
            "expiry_provenance": "UNKNOWN",
            "expiry_note": "jwt_missing_exp_claim",
        }
    exp_i = int(exp)
    expires_at = datetime.fromtimestamp(exp_i, UTC).isoformat()
    if iat is not None:
        expires_in = max(0, exp_i - int(iat))
    else:
        # Fall back to remaining lifetime from now (still derived from exp)
        now = int(datetime.now(UTC).timestamp())
        expires_in = max(0, exp_i - now)
    return {
        "expires_in": expires_in,
        "expires_at": expires_at,
        "expiry_provenance": "jwt_exp_claim",
    }


def with_token_expiry(body: dict[str, Any]) -> dict[str, Any]:
    """Augment an auth response that already contains access_token (additive)."""
    out = dict(body)
    token = (out.get("access_token") or "").strip()
    if not token:
        out.setdefault("expires_in", None)
        out.setdefault("expires_at", None)
        out["expiry_provenance"] = "UNKNOWN"
        out["expiry_note"] = "no_access_token"
        return out
    meta = expiry_from_access_token(token)
    # Prefer freshly derived values over any hardcoded peer expires_in
    out["expires_in"] = meta["expires_in"]
    out["expires_at"] = meta["expires_at"]
    out["expiry_provenance"] = meta.get("expiry_provenance")
    if meta.get("expiry_note"):
        out["expiry_note"] = meta["expiry_note"]
    return out
