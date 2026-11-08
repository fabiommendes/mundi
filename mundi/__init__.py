"""Mundi: data about countries and sub-regions of the world (1.0 rewrite in progress)."""

from mundi import errors
from mundi._providers import ProviderInfo, close, providers, snapshot_id
from mundi._region import Region, RegionSet, region, regions

__version__ = "1.0.0a0"

__all__ = [
    "ProviderInfo",
    "Region",
    "RegionSet",
    "__version__",
    "close",
    "errors",
    "providers",
    "region",
    "regions",
    "snapshot_id",
]
