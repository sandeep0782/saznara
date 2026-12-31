
"""
Universal marketplace adapter contract.

Adapters must explicitly implement supported operations.
Unsupported operations fail closed.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


class OctoAdapterError(Exception):

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class AdapterContext:

    account_id: int
    capability_id: int
    marketplace: str
    method: str
    dataset: str
    run_id: str
    attempt: int


@dataclass(frozen=True, slots=True)
class RetrievalWindow:

    start_at: datetime
    end_at: datetime
    cursor_version: int


@dataclass(frozen=True, slots=True)
class RetrievalResult:

    artifact_ids: tuple[int, ...]
    records_received: int
    window_complete: bool
    source_watermark: datetime | None = None


class BaseMarketplaceAdapter(ABC):

    marketplace = ""
    method = ""

    @abstractmethod
    def supported_datasets(self):
        """Return explicitly supported datasets."""
        raise NotImplementedError

    def supports_dataset(self, dataset):

        return dataset in self.supported_datasets()

    def verify_authorization(self, context):

        raise OctoAdapterError(
            "AUTHORIZATION_NOT_IMPLEMENTED"
        )

    def retrieve(self, context, window):

        raise OctoAdapterError(
            "RETRIEVAL_NOT_IMPLEMENTED"
        )
