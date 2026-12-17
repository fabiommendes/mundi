"""The core's static table of first-party providers (ADR 0008, spec REQ-44).

It maps each first-party provider id to its distribution and to the code systems it
registers, so an error can say "install mundi-data-X" when the provider is missing. The
table is static on purpose: a provider that is not installed cannot be asked.

Systems are written ``SCOPE-SYSTEM``, as in ``_mundi_namespaces``. A provider id never
changes, and a split of a distribution keeps the ids (ADR 0008), so rows are only added.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from mundi.errors import ProviderNotInstalled

__all__ = ["FIRST_PARTY", "FirstParty", "distribution_of", "not_installed", "owner_of_system"]


@dataclass(frozen=True)
class FirstParty:
    """One first-party provider: where it ships and which code systems it registers."""

    provider: str
    distribution: str
    systems: tuple[str, ...] = ()


def _rows(*rows: FirstParty) -> Mapping[str, FirstParty]:
    return {row.provider: row for row in rows}


FIRST_PARTY: Mapping[str, FirstParty] = _rows(
    FirstParty("mundi", "mundi-spine", ("XX-M49",)),
    FirstParty("wpp", "mundi-data-un"),
    FirstParty("wesp", "mundi-data-un", ("XX-WESP",)),
    FirstParty("hdr", "mundi-data-un"),
    FirstParty("wup", "mundi-data-un", ("XX-WUP",)),
    FirstParty("codps", "mundi-data-un"),
    FirstParty(
        "dtb",
        "mundi-data-ibge",
        (
            "BR-RGN",
            "BR-MESO",
            "BR-MICRO",
            "BR-RGINT",
            "BR-RGI",
            "BR-MUN",
            "BR-MUN6",
            "BR-DIST",
            "BR-SUBDIST",
        ),
    ),
    FirstParty("ibgepop", "mundi-data-ibge"),
    FirstParty("ibgegdp", "mundi-data-ibge"),
    FirstParty("censo2022", "mundi-data-ibge"),
    FirstParty("susterr", "mundi-data-datasus", ("BR-CIR", "BR-MACSUS")),
    FirstParty("cnes", "mundi-data-datasus"),  # reserved (ADR 0008)
    FirstParty("naturalearth", "mundi-data-naturalearth"),
    FirstParty("wdi", "mundi-data-worldbank"),
    FirstParty("wgi", "mundi-data-worldbank"),
    FirstParty("factbook", "mundi-data-factbook"),
    FirstParty("cldr", "mundi-data-unicode"),
)
"""Provider id to its row. ``cnes`` is reserved and registers no system yet."""

_OWNERS: Mapping[str, str] = {
    system: row.provider for row in FIRST_PARTY.values() for system in row.systems
}


def distribution_of(provider: str) -> str | None:
    """The distribution that ships ``provider``, or ``None`` when it is not first-party."""
    row = FIRST_PARTY.get(provider)
    return None if row is None else row.distribution


def owner_of_system(system: str) -> str | None:
    """The first-party provider that registers ``SCOPE-SYSTEM``, or ``None``."""
    return _OWNERS.get(system)


def not_installed(provider: str) -> ProviderNotInstalled:
    """The error for a provider id that is not installed.

    It names the distribution to install for a first-party provider and says
    "no provider 'x' installed" otherwise. It is returned, not raised.
    """
    distribution = distribution_of(provider)
    if distribution is None:
        return ProviderNotInstalled(f"no provider {provider!r} installed")
    return ProviderNotInstalled(
        f"provider {provider!r} is not installed: install {distribution}", distribution
    )
