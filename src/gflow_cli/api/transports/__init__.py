"""Transport strategy registry + selection factory.

See docs/superpowers/specs/2026-05-11-gflow-cli-b007-transport-strategy-design.md § 4.2.
"""

from __future__ import annotations


from gflow_cli.api.transports.base import FlowTransportStrategy
from gflow_cli.errors import ConfigurationError

# Strategy implementations registered via _registry().
# Imports are deferred (function-scoped) to keep module import cheap and to
# avoid pulling playwright/httpx into the import path until a strategy is
# actually instantiated.

# HANDU exposes only the interactive Flow UI.
_DEFAULT_TRANSPORT = "ui_automation"

EXPERIMENTAL_TRANSPORTS: tuple[str, ...] = (
    "evaluate_fetch",
    "bearer",
    "sapisidhash",
)

# Experimental transports whose ``setup()`` discards a caller-supplied ``page=``
# and re-acquires the profile ``ProfileLease`` under a fresh Playwright launch
# (bearer.py / sapisidhash.py). They therefore CANNOT run inside a FlowApiClient
# that already holds the lease — the second acquire self-locks with
# ProfileLockedError. ``evaluate_fetch`` is dual-mode (it reuses a shared page and
# takes no second lease) so it is intentionally excluded. FlowApiClient uses this
# set to refuse such a transport with a clear error instead of the opaque lock.
# ponytail: hand-maintained set — if a new transport re-acquires the lease, add it
# here (promote to a transport class attribute once there are more than two).
STANDALONE_ONLY_TRANSPORTS: frozenset[str] = frozenset({"bearer", "sapisidhash"})


def _registry() -> dict[str, type[FlowTransportStrategy]]:
    """Lazy registry import — keeps the factory cheap to import."""
    from gflow_cli.api.transports.ui_automation import UiAutomationTransport

    return {"ui_automation": UiAutomationTransport}


def transport_choices() -> list[str]:
    return ["ui_automation"]


def resolve_transport_name(name: str | None = None) -> str:
    if name not in (None, "", "ui_automation"):
        raise ConfigurationError("HANDU: only ui_automation is available for manual verification.")
    return "ui_automation"


def make_transport(name: str | None = None) -> FlowTransportStrategy:
    """Build the interactive transport."""
    resolved = resolve_transport_name(name)
    registry = _registry()
    klass = registry.get(resolved)
    if klass is None:
        msg = f"Transport {resolved!r} is not registered. Valid options: {sorted(registry)}."
        raise ConfigurationError(
            msg,
        )
    return klass()


__all__ = [
    "EXPERIMENTAL_TRANSPORTS",
    "STANDALONE_ONLY_TRANSPORTS",
    "FlowTransportStrategy",
    "make_transport",
    "resolve_transport_name",
    "transport_choices",
]
