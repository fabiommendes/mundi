"""Performance acceptance of the batch and single reads (issue core-reads, Breaker p4)."""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from mundi_build.schema import ColumnSpec

from mundi import _providers, _select
from mundi._region import RegionSet, region
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import (
    SPINE_VERSION,
    full_region_table,
    make_world_spine,
    relation_table,
    typed_table,
)

N_MUNICIPALITIES = 5570
N_BATCH = 50_000
N_TABLE = 60_000


def mun_id(i: int) -> str:
    return f"BR-MUN:{1100015 + 17 * i:07d}"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[list[str]]:
    base: Path = tmp_path_factory.mktemp("perf")
    ids = [mun_id(i) for i in range(N_MUNICIPALITIES)]
    rows = [(i, f"M{i}", "subdivision", "BR", "BR", 2, None, None, None, None, None) for i in ids]
    big = [f"BR-BIG:{i:07d}" for i in range(N_TABLE)]
    data = typed_table(
        "pop",
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("population", "Int64")),
        {"id": [*ids, *big], "population": list(range(N_MUNICIPALITIES + N_TABLE))},
    )
    _providers._set_registry(
        {
            "mundi": make_world_spine(base),
            "dtb": make_provider(
                base, "dtb", data_version=SPINE_VERSION, tables=[full_region_table(rows)]
            ),
            "popx": make_provider(base, "popx", data_version=SPINE_VERSION, tables=[data]),
        }
    )
    _select.select(["popx.population"], ids[:1])  # take the snapshot and the catalog
    yield ids
    _providers._set_registry(None)


def best_of(runs: int, fn: Callable[[], object]) -> float:
    """Return the best CPU time of `runs` calls; wall time would fail on a loaded machine."""
    times: list[float] = []
    for _ in range(runs):
        start = time.process_time()
        fn()
        times.append(time.process_time() - start)
    return min(times)


def test_select_of_50k_ids_takes_under_200_ms(world: list[str]) -> None:
    sample = random.Random(1).sample([f"BR-BIG:{i:07d}" for i in range(N_TABLE)], N_BATCH)
    elapsed = best_of(3, lambda: _select.select(["popx.population"], sample))
    assert elapsed < 0.2, f"{elapsed:.3f}s"
    assert len(_select.select(["popx.population"], sample)) == N_BATCH


def test_5570_region_lookups_in_a_loop_take_under_500_ms(world: list[str]) -> None:
    ids = world

    def loop() -> list[object]:
        return [region(i)["popx.population"] for i in ids]

    # The first pass is the cold one: no region is interned yet, each id is checked.
    elapsed = best_of(1, loop)
    assert elapsed < 0.5, f"{elapsed:.3f}s"
    assert loop()[10] == 10


def test_5570_lookups_after_prefetch_are_dictionary_hits(world: list[str]) -> None:
    rs = RegionSet(world).prefetch(["popx.population", "name"])

    def loop() -> list[object]:
        return [r["popx.population"] for r in rs]

    assert best_of(3, loop) < 0.05


@pytest.fixture(scope="module")
def nested_world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[list[str]]:
    """5,570 municipalities in 27 states of BR, in a provider other than the spine."""
    base: Path = tmp_path_factory.mktemp("nesting")
    ids = [mun_id(i) for i in range(N_MUNICIPALITIES)]
    states = [f"BR-S{k:02d}" for k in range(27)]
    rows = [(i, f"M{i}", "subdivision", "BR", "BR", 2, None, None, None, None, None) for i in ids]
    edges = [(i, states[n % 27], "default") for n, i in enumerate(ids)]
    population = typed_table(
        "pop",
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("population", "Int64")),
        {"id": ids, "population": list(range(N_MUNICIPALITIES))},
    )
    _providers._set_registry(
        {
            "mundi": make_world_spine(base),
            "dtb": make_provider(
                base,
                "dtb",
                data_version=SPINE_VERSION,
                tables=[full_region_table(rows), relation_table(edges)],
            ),
            "popx": make_provider(base, "popx", data_version=SPINE_VERSION, tables=[population]),
        }
    )
    _select.select(["popx.population"], ids[:1])
    yield ids
    _providers._set_registry(None)


def test_the_nesting_check_of_5570_municipalities_takes_under_50_ms(
    nested_world: list[str],
) -> None:
    members = RegionSet(nested_world)
    elapsed = best_of(3, lambda: _select.find_nested(members.ids))
    assert _select.find_nested(members.ids) is None
    assert elapsed < 0.05, f"{elapsed:.3f}s"
    assert members.aggregate("popx.population") == sum(range(N_MUNICIPALITIES))
