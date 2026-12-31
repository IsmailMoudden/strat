"""One place that knows which Claude endpoint the lab talks to, and what that endpoint supports.

Two providers, chosen with ``ENERGYLAB_PROVIDER``:

* ``anthropic`` (default): the Claude API. Credentials: ``ANTHROPIC_API_KEY`` or an ``ant auth login`` profile.
  Server-side refusal fallbacks, current web search / web fetch tools.
* ``foundry``: Claude on Microsoft Foundry (Azure AI Foundry). Credentials: ``ANTHROPIC_FOUNDRY_API_KEY`` and
  ``ANTHROPIC_FOUNDRY_RESOURCE`` (the Foundry resource name), or ``ANTHROPIC_FOUNDRY_BASE_URL``; with
  ``ENERGYLAB_FOUNDRY_ENTRA=1`` an Entra ID token from ``azure-identity`` (managed identity on Azure) is used
  instead of a key. ``ENERGYLAB_FOUNDRY_HOSTING`` says how the deployment is hosted: ``azure`` (default) serves
  only the basic web tools and Claude Opus 5.5 as the newest Opus; ``anthropic`` serves the current ones.
  Foundry has no server-side fallbacks, so the SDK's client-side refusal middleware is registered instead.

Everything else in the lab (analyst, desk agents, chat) asks this module for a client and for request options,
so moving from the Claude API to an Azure deployment is a configuration change, not a code change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass(frozen=True)
class Profile:
    provider: str          # anthropic | foundry
    hosting: str           # anthropic | azure (only meaningful for foundry)
    model: str
    fast_model: str        # cheaper model for bulk or simple calls (summaries, synthesis)
    effort: str

    @property
    def server_fallbacks(self) -> bool:
        return self.provider == "anthropic"

    @property
    def web_tool_versions(self) -> tuple[str, str]:
        if self.provider == "foundry" and self.hosting == "azure":
            return "web_search_20250305", "web_fetch_20250910"
        return "web_search_20260318", "web_fetch_20260318"


def profile() -> Profile:
    provider = os.environ.get("ENERGYLAB_PROVIDER", "anthropic").lower()
    hosting = os.environ.get("ENERGYLAB_FOUNDRY_HOSTING", "azure").lower() if provider == "foundry" else "anthropic"
    default_model = "claude-opus-5-5" if (provider == "foundry" and hosting == "azure") else "claude-opus-5-6"
    return Profile(
        provider=provider,
        hosting=hosting,
        model=os.environ.get("ENERGYLAB_MODEL", default_model),
        fast_model=os.environ.get("ENERGYLAB_FAST_MODEL", "claude-sonnet-5-6"),
        effort=os.environ.get("ENERGYLAB_EFFORT", "high"),
    )


def available() -> bool:
    """Best-effort check that credentials are configured (no network call)."""
    p = profile()
    if p.provider == "foundry":
        has_target = bool(os.environ.get("ANTHROPIC_FOUNDRY_RESOURCE") or os.environ.get("ANTHROPIC_FOUNDRY_BASE_URL"))
        has_auth = bool(os.environ.get("ANTHROPIC_FOUNDRY_API_KEY") or os.environ.get("ENERGYLAB_FOUNDRY_ENTRA"))
        return has_target and has_auth
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


def get_client():
    """A Claude client for the configured provider, or a RuntimeError saying how to configure it."""
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Install the AI extra: pip install -e '.[ai]'") from e
    p = profile()
    if p.provider == "anthropic":
        return anthropic.Anthropic()
    if p.provider != "foundry":
        raise RuntimeError(f"ENERGYLAB_PROVIDER must be 'anthropic' or 'foundry', not {p.provider!r}")
    middleware = [anthropic.BetaRefusalFallbackMiddleware([{"model": "claude-opus-4-8"}])]
    kwargs: dict = {"middleware": middleware}
    if os.environ.get("ANTHROPIC_FOUNDRY_BASE_URL"):
        kwargs["base_url"] = os.environ["ANTHROPIC_FOUNDRY_BASE_URL"]
    else:
        kwargs["resource"] = os.environ.get("ANTHROPIC_FOUNDRY_RESOURCE")
    if os.environ.get("ENERGYLAB_FOUNDRY_ENTRA"):
        try:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Entra ID auth needs: pip install azure-identity") from e
        kwargs["azure_ad_token_provider"] = get_bearer_token_provider(
            DefaultAzureCredential(), "https://ai.azure.com/.default")
    else:
        kwargs["api_key"] = os.environ.get("ANTHROPIC_FOUNDRY_API_KEY")
    return anthropic.AnthropicFoundry(**kwargs)


def request_options() -> dict:
    """Extra keyword arguments for ``client.beta.messages.*`` calls: server-side fallbacks where available."""
    if profile().server_fallbacks:
        return {"betas": [FALLBACK_BETA], "fallbacks": "default"}
    return {}


def runner_options() -> dict:
    """Options for ``client.beta.messages.tool_runner``: as ``request_options``, and with server-side fallbacks the
    runner's message thread is turned off (a thread skips fallback models on Opus 5.6 / Sonnet 5.6)."""
    opts = request_options()
    if "fallbacks" in opts:
        opts["thread"] = False
    return opts


def web_tools(max_searches: int = 6, max_fetches: int = 6) -> list[dict]:
    """Server-side web search and web fetch tool definitions for the configured endpoint."""
    if os.environ.get("ENERGYLAB_NO_WEB"):
        return []
    search, fetch = profile().web_tool_versions
    return [
        {"type": search, "name": "web_search", "max_uses": max_searches},
        {"type": fetch, "name": "web_fetch", "max_uses": max_fetches},
    ]
