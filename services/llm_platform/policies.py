"""Routing policies for credit-aware multi-provider selection."""
from __future__ import annotations

from enum import Enum


class RoutingPolicy(str, Enum):
    LOCAL_ONLY = "LOCAL_ONLY"
    CREDIT_FIRST = "CREDIT_FIRST"  # default development
    QUALITY_FIRST = "QUALITY_FIRST"
    CONSENSUS = "CONSENSUS"


# Local fallback — never auto-load A4B
LOCAL_E4B_MODEL = "google/gemma-4-e4b"

# Quality rank (higher = preferred under QUALITY_FIRST). Local is always available backup.
PROVIDER_QUALITY: dict[str, int] = {
    "openai": 90,
    "google": 80,
    "azure": 75,
    "anthropic": 85,
    "local": 40,
}

# Base cost rank for CREDIT_FIRST. Router elevates confirmed commercial
# (OPERATOR_ALLOWANCE / PROVIDER_API with remaining) above local; otherwise
# local stays preferred free fallback. Never treat UNKNOWN as free.
PROVIDER_CREDIT_PRIORITY: dict[str, int] = {
    "local": 100,
    "google": 70,
    "openai": 50,
    "azure": 40,
    "anthropic": 30,
}

SUPPORTED_REVIEW_PROVIDERS = ("local", "openai", "google")
