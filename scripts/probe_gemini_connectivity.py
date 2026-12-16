#!/usr/bin/env python3
"""Authorized Gemini connectivity probe — never prints API key values.

Uses GOOGLE_API_KEY / GEMINI_API_KEY after bootstrap. Does not bill beyond
provider health_check / models list. Refuses if ADK_GOOGLE_ALLOW_PAID is needed
for a paid chat (this script does not send chat completions by default).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone


def main() -> int:
    # Ensure ADK package imports
    sys.path.insert(0, os.getcwd())
    from services.llm_platform.env_bootstrap import bootstrap_llm_env

    boot = bootstrap_llm_env()
    if not boot.ok:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "GOOGLE/GEMINI key CONFLICT",
                    "conflicts": boot.conflicts,
                }
            )
        )
        return 2

    key_present = bool(
        (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    )
    out = {
        "probed_at": datetime.now(timezone.utc).isoformat(),
        "bootstrap_ok": boot.ok,
        "google_or_gemini_key_present": key_present,
        "allow_paid": (os.getenv("ADK_GOOGLE_ALLOW_PAID") or "0").strip(),
        "credential_ok": None,
        "selected_model": None,
        "balance_source": None,
        "probe_error": None,
        "a4b_benchmark": "NOT_RUN",
    }
    if not key_present:
        out["ok"] = False
        out["probe_error"] = "no GOOGLE_API_KEY/GEMINI_API_KEY"
        print(json.dumps(out, indent=2))
        return 1

    from services.llm_platform.discovery import discover_google, discovery_as_dict

    d = discover_google()
    payload = discovery_as_dict(d)
    out["ok"] = bool(d.credential_ok)
    out["credential_ok"] = d.credential_ok
    out["selected_model"] = d.selected_model
    out["balance_source"] = d.balance_source
    out["probe_error"] = d.probe_error
    out["models_count"] = len(d.models)
    out["unknown_balance_is_not_free"] = payload.get("unknown_balance_is_not_free")
    # Never include secrets
    print(json.dumps(out, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
