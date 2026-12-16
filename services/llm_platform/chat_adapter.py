"""Thin adapter over shared-libraries providers (no duplicated client stack)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from llm.base import LLMRequest, LLMResponse, Message, ModelRole
from services.llm_platform.policies import LOCAL_E4B_MODEL

log = logging.getLogger("services.llm_platform.chat_adapter")


@dataclass
class ChatOutcome:
    content: str
    model: str
    provider: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    raw: LLMResponse | None = None


def _build_provider(name: str) -> Any:
    from llm.client import _build_provider as shared_build

    return shared_build(name)


def default_model_for(provider: str, *, role: ModelRole = ModelRole.HEAVY) -> str:
    if provider == "local":
        return LOCAL_E4B_MODEL
    p = _build_provider(provider)
    return p.get_model(role)


async def chat_via_provider(
    provider: str,
    *,
    system: str,
    user: str,
    model_id: str | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.1,
    response_format: dict[str, Any] | None = None,
) -> ChatOutcome:
    """Call one shared-libraries provider. Local forces E4B; never A4B."""
    if provider == "local":
        model_id = LOCAL_E4B_MODEL
    elif not model_id:
        model_id = default_model_for(provider)

    # Guard: never auto-load A4B / 26B
    if "a4b" in (model_id or "").lower() or "26b" in (model_id or "").lower():
        log.warning("rejecting A4B/26B model %s → %s", model_id, LOCAL_E4B_MODEL)
        provider = "local"
        model_id = LOCAL_E4B_MODEL

    p = _build_provider(provider)
    meta: dict[str, Any] = {"model_id": model_id}
    if response_format is not None:
        # LocalProvider OpenAI client may accept response_format via kwargs —
        # only Local/OpenAI paths currently honor this; others ignore safely.
        meta["response_format"] = response_format

    # Prefer kwargs if LocalProvider supports them; otherwise metadata model_id
    request = LLMRequest(
        messages=[
            Message(role="system", content=system),
            Message(role="user", content=user),
        ],
        role=ModelRole.HEAVY,
        max_tokens=max_tokens,
        temperature=temperature,
        metadata=meta,
    )

    # OpenAI / Local: inject response_format into create() when present
    if provider in {"openai", "local"} and response_format is not None:
        res = await _chat_with_response_format(p, request, response_format)
    else:
        res = await p.chat(request)

    return ChatOutcome(
        content=res.content or "",
        model=res.model_used or model_id or "",
        provider=provider,
        input_tokens=res.input_tokens or None,
        output_tokens=res.output_tokens or None,
        latency_ms=float(res.latency_ms or 0),
        raw=res,
    )


async def _chat_with_response_format(
    provider_obj: Any, request: LLMRequest, response_format: dict[str, Any]
) -> LLMResponse:
    """Best-effort OpenAI-compatible response_format without peer edits."""
    import time

    model_id = request.metadata.get("model_id") or provider_obj.get_model(request.role)
    messages = [{"role": m.role, "content": m.content} for m in request.messages]
    client = getattr(provider_obj, "_client", None)
    if client is None:
        return await provider_obj.chat(request)
    t0 = time.monotonic()
    create = client.chat.completions.create
    res = await create(
        model=model_id,
        messages=messages,
        max_tokens=request.max_tokens,
        temperature=request.temperature,
        response_format=response_format,
        stream=False,
    )
    latency = (time.monotonic() - t0) * 1000

    return LLMResponse(
        content=res.choices[0].message.content or "",
        model_used=model_id,
        provider=provider_obj.provider_name,
        role=request.role,
        input_tokens=getattr(res.usage, "prompt_tokens", 0) or 0,
        output_tokens=getattr(res.usage, "completion_tokens", 0) or 0,
        latency_ms=latency,
    )
