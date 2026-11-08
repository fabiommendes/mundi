"""Mundi: data about countries and sub-regions of the world (1.0 rewrite in progress)."""

from mundi import errors
from mundi._names import bind
from mundi._providers import ProviderInfo, close, providers, snapshot_id
from mundi._region import Region, RegionSet, countries, region, regions

__version__ = "1.0.0a0"

__all__ = [
    "ProviderInfo",
    "Region",
    "RegionSet",
    "__version__",
    "bind",
    "close",
    "countries",
    "errors",
    "providers",
    "region",
    "regions",
    "snapshot_id",
]
