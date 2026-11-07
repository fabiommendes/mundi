"""Mundi: data about countries and sub-regions of the world (1.0 rewrite in progress)."""

from mundi import errors
from mundi._providers import ProviderInfo, close, providers, snapshot_id

__version__ = "1.0.0a0"

__all__ = [
    "ProviderInfo",
    "__version__",
    "close",
    "errors",
    "providers",
    "snapshot_id",
]
