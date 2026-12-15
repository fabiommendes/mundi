"""Mundi: data about countries and sub-regions of the world (1.0 rewrite in progress)."""

import mundi._accessor  # noqa: F401  (registers the DataFrame.mundi accessor)
from mundi import errors
from mundi._names import bind
from mundi._providers import ProviderInfo, close, providers, snapshot_id
from mundi._region import Region, RegionSet, countries, region, regions
from mundi._resolve import code
from mundi._search import search
from mundi._select import provenance, select
from mundi._verify import VerifyReport, verify

__version__ = "1.0.0a1"

__all__ = [
    "ProviderInfo",
    "Region",
    "RegionSet",
    "VerifyReport",
    "__version__",
    "bind",
    "close",
    "code",
    "countries",
    "errors",
    "provenance",
    "providers",
    "region",
    "regions",
    "search",
    "select",
    "snapshot_id",
    "verify",
]
