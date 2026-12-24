"""HANDU: leave verification to the user in Google's visible browser."""
from __future__ import annotations

import asyncio
import sys
from typing import Any

from gflow_cli.errors import RecaptchaError

__all__ = ["RecaptchaError", "TokenMinter", "discover_site_key", "install_manual_check"]

_MESSAGE = (
    "HANDU: automatic reCAPTCHA token generation is disabled. "
    "Use the visible Flow UI. If this operation requires a token, "
    "complete it manually in Flow. Do not resubmit automatically."
)


async def discover_site_key(page: Any) -> str:
    raise RecaptchaError(_MESSAGE, retryable=False)


class TokenMinter:
    """Compatibility boundary for callers that cannot use the UI."""

    def __init__(self, page: Any, *, mint_evaluate_kwargs: dict[str, Any] | None = None):
        pass

    async def site_key(self) -> str:
        raise RecaptchaError(_MESSAGE, retryable=False)

    async def mint(self, action: str) -> str:
        raise RecaptchaError(_MESSAGE, retryable=False)


async def install_manual_check(page: Any) -> None:
    """Pause Playwright actionability checks on visible challenges only."""
    # Ignore the small invisible Enterprise badge.
    challenge = page.locator(
        'iframe[src*="/recaptcha/"][src*="/bframe"]:visible, '
        'iframe[src*="/recaptcha/"][src*="/anchor"][width="304"]:visible, '
        'iframe[title*="recaptcha challenge" i]:visible'
    ).first

    async def wait_for_user() -> None:
        print("HANDU WAITING_FOR_USER: verify in Chrome. Do not resubmit.", file=sys.stderr)
        await page.bring_to_front()
        deadline = asyncio.get_running_loop().time() + 120
        while await challenge.count():
            if asyncio.get_running_loop().time() >= deadline:
                raise RecaptchaError("HANDU: check Flow before retrying.", retryable=False)
            await asyncio.sleep(0.5)

    await page.add_locator_handler(challenge, wait_for_user)
