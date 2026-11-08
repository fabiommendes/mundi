"""Exceptions and warnings of mundi (spec REQ-60, ADR 0010).

Later waves add classes here and never rename or move the existing ones.
"""

from __future__ import annotations

__all__ = [
    "AmbiguousColumn",
    "AmbiguousRegion",
    "LegacyIdError",
    "MundiStaleDataWarning",
    "OverlayAggregationError",
    "ProviderDisabled",
    "ProviderNotInstalled",
    "RegionLookupError",
    "StrictNameError",
    "UnknownColumn",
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


class UnknownColumn(KeyError):
    """No enabled provider exports the column, or the provider has no such column."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""


class AmbiguousColumn(LookupError):
    """A short column name is exported by several providers.

    ``candidates`` lists the qualified names (``provider.column``), ascending. Fix it with
    a qualified name or with ``mundi.bind``.
    """

    def __init__(self, message: str, candidates: list[str] | tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.candidates: list[str] = sorted(candidates)


class StrictNameError(LookupError):
    """A short column name was used while ``MUNDI_STRICT_NAMES=1``.

    ``candidates`` lists the qualified names the short name would resolve to, ascending.
    """

    def __init__(self, message: str, candidates: list[str] | tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.candidates: list[str] = sorted(candidates)


class OverlayAggregationError(ValueError):
    """A sum over the members of an overlay relation, which overlap (ADR 0011)."""
