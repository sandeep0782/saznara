
"""
Explicit marketplace adapter registry.

No implicit fallback or automatic authorization.
"""

from main.services.octo_adapters.base import (
    BaseMarketplaceAdapter,
    OctoAdapterError,
)


class MarketplaceAdapterRegistry:

    def __init__(self):

        self._adapters = {}

    def register(self, adapter_class):

        if (
            not isinstance(adapter_class, type)
            or not issubclass(
                adapter_class,
                BaseMarketplaceAdapter,
            )
        ):
            raise OctoAdapterError(
                "INVALID_ADAPTER"
            )

        marketplace = adapter_class.marketplace
        method = adapter_class.method

        if (
            not isinstance(marketplace, str)
            or not marketplace.strip()
            or method not in (
                "manual",
                "browser",
                "api",
            )
        ):
            raise OctoAdapterError(
                "INVALID_ADAPTER_IDENTITY"
            )

        key = (
            marketplace.strip().upper(),
            method,
        )

        if key in self._adapters:
            raise OctoAdapterError(
                "ADAPTER_ALREADY_REGISTERED"
            )

        self._adapters[key] = adapter_class

    def resolve(
        self,
        *,
        marketplace,
        method,
        dataset,
    ):

        key = (
            marketplace.strip().upper(),
            method,
        )

        adapter_class = self._adapters.get(key)

        if adapter_class is None:
            raise OctoAdapterError(
                "ADAPTER_NOT_CONFIGURED"
            )

        adapter = adapter_class()

        if not adapter.supports_dataset(dataset):
            raise OctoAdapterError(
                "DATASET_NOT_SUPPORTED"
            )

        return adapter

    def registered_adapters(self):

        return tuple(
            sorted(self._adapters.keys())
        )


registry = MarketplaceAdapterRegistry()
