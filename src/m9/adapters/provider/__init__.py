"""Credential-free, network-free refusal boundary; no provider is selected."""

from typing import NoReturn

from m9.contracts import BoundaryError


class ProviderUnavailable(BoundaryError):
    """Live construction has no dispatch authorization or transport."""


class RefusingProvider:
    """No SDK, credentials, endpoint, retries or request inspection."""

    def generate(self, request: object = None) -> NoReturn:
        raise ProviderUnavailable("live_disabled_source_only")
