"""Exceptions and warnings of mundi (spec REQ-60, ADR 0010).

Later waves add classes here and never rename or move the existing ones.
"""

from __future__ import annotations

__all__ = [
    "AmbiguousRegion",
    "LegacyIdError",
    "MundiStaleDataWarning",
    "ProviderDisabled",
    "ProviderNotInstalled",
    "RegionLookupError",
    "UnknownRegion",
    "UntypedSegmentError",
]


class RegionLookupError(LookupError):
    """Base class of every lookup failure of ``code()`` (REQ-60)."""


class UnknownRegion(RegionLookupError):
    """Nothing matches the query."""


class AmbiguousRegion(RegionLookupError):
    """Several regions match the query; ``candidates`` lists their ids, ascending."""

    def __init__(self, message: str, candidates: list[str] | tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.candidates: list[str] = sorted(candidates)


class UntypedSegmentError(RegionLookupError):
    """An untyped path segment names a region below the spine; ``systems`` is sorted."""

    def __init__(self, message: str, systems: list[str] | tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.systems: list[str] = sorted(systems)


class ProviderNotInstalled(RegionLookupError):
    """The provider of a system, or a provider id, is not installed.

    ``distribution`` is the PyPI distribution to install, or ``None`` when it is unknown.
    """

    def __init__(self, message: str, distribution: str | None = None) -> None:
        super().__init__(message)
        self.distribution: str | None = distribution


class LegacyIdError(RegionLookupError):
    """A 0.x id that is not portable (REQ-43)."""


class ProviderDisabled(RuntimeError):
    """A disabled provider was used. ``reason`` is what ``mundi.providers()`` reports."""

    def __init__(self, provider: str, reason: str) -> None:
        super().__init__(f"provider {provider!r} is disabled: {reason}")
        self.provider: str = provider
        self.reason: str = reason


class MundiStaleDataWarning(UserWarning):
    """A ``data.sqlite`` of an editable install is older than its committed inputs."""
