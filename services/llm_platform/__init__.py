"""Credit-aware multi-provider LLM platform (reuses shared-libraries providers)."""

from services.llm_platform.policies import RoutingPolicy

__all__ = ["RoutingPolicy", "CreditAwareRouter"]


def __getattr__(name: str):
    if name == "CreditAwareRouter":
        from services.llm_platform.router import CreditAwareRouter

        return CreditAwareRouter
    raise AttributeError(name)
