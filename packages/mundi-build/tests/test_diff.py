"""The release diff engine on in-memory fixtures (AT-11..AT-14, AT-16, AT-28, AT-29, AT-36).

Every case builds a previous and a current extraction by hand. The DATASUS cases are
synthetic: they reproduce the shapes and the numbers of
``dev/notes/source-facts-for-the-spine-and-m2-m3-providers.md`` (member counts, Jaccard
0.875, 0.900, 0.800, 0.32) without any real DATASUS file.
"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import pandas as pd
import pytest
from mundi_build.diff import (
    ByCode,
    ByMembers,
    DiffError,
    DiffResult,
    Previous,
    Tables,
    View,
    diff,
)

RELEASE = dt.date(2026, 2, 17)
VERSION = "2026.11.0"
CIR = "cir"
MACSUS = "macsus"

Regions = Mapping[str, tuple[str, str | None]]


# ------------------------------------------------------------------------- builders


def _dates(values: Sequence[Any]) -> pd.Series:
    stamps = pd.to_datetime(pd.Series(list(values), dtype=object))
    return stamps.astype("datetime64[s]")


def _strings(values: Sequence[Any]) -> pd.Series:
    return pd.Series(list(values), dtype="string")


def _category(values: Sequence[Any], levels: Sequence[str]) -> pd.Series:
    return pd.Series(list(values), dtype=pd.CategoricalDtype(list(levels)))


def _prov(count: int) -> pd.Series:
    return pd.Series([1] * count, dtype="Int64")


def region_frame(
    regions: Regions,
    retired: Mapping[str, dt.date] | None = None,
    started: Mapping[str, dt.date] | None = None,
) -> pd.DataFrame:
    retired, started = retired or {}, started or {}
    ids = list(regions)
    return pd.DataFrame(
        {
            "id": _strings(ids),
            "name": _strings([regions[i][0] for i in ids]),
            "type": _strings(["subdivision"] * len(ids)),
            "valid_from": _dates([started.get(i) for i in ids]),
            "valid_to": _dates([retired.get(i) for i in ids]),
            "parent_id": _strings([regions[i][1] for i in ids]),
            "_prov": _prov(len(ids)),
        }
    )


def relation_frame(regions: Regions, links: Iterable[tuple[str, str, str]] = ()) -> pd.DataFrame:
    edges = [(i, p, "default") for i, (_, p) in regions.items() if p is not None]
    edges += list(links)
    return pd.DataFrame(
        {
            "child": _strings([e[0] for e in edges]),
            "parent": _strings([e[1] for e in edges]),
            "relation": _strings([e[2] for e in edges]),
            "_prov": _prov(len(edges)),
        }
    )


KINDS = ["former_name", "common_name", "successor", "alternate_code"]


def alias_frame(rows: Iterable[tuple[str, str, str, dt.date | None]] = ()) -> pd.DataFrame:
    listed = list(rows)
    return pd.DataFrame(
        {
            "alias": _strings([r[0] for r in listed]),
            "kind": _category([r[1] for r in listed], KINDS),
            "id": _strings([r[2] for r in listed]),
            "valid_to": _dates([r[3] for r in listed]),
            "source": _strings(["fixture"] * len(listed)),
            "_prov": _prov(len(listed)),
        }
    )


def ids_frame(rows: Iterable[Mapping[str, Any]] = ()) -> pd.DataFrame:
    listed = list(rows)

    def column(name: str) -> list[Any]:
        return [r.get(name) for r in listed]

    return pd.DataFrame(
        {
            "id": _strings(column("id")),
            "system": _strings(column("system")),
            "key": _strings(column("key")),
            "name": _strings(column("name")),
            "reason": _category(column("reason"), ["minted", "disambiguation", "user_assigned"]),
            "effective": _dates(column("effective")),
            "minted_in": _strings([r.get("minted_in", "2026.11.0") for r in listed]),
            "_prov": _prov(len(listed)),
        }
    )


def disambiguation(
    rid: str, system: str, key: str, name: str, effective: dt.date
) -> dict[str, Any]:
    return {
        "id": rid,
        "system": system,
        "key": key,
        "name": name,
        "reason": "disambiguation",
        "effective": effective,
    }


def edge_frame(
    rows: Iterable[tuple[str, str, str | None, str | None, dt.date, str]] = (),
) -> pd.DataFrame:
    listed = list(rows)
    return pd.DataFrame(
        {
            "child": _strings([r[0] for r in listed]),
            "relation": _strings([r[1] for r in listed]),
            "old_parent": _strings([r[2] for r in listed]),
            "new_parent": _strings([r[3] for r in listed]),
            "effective": _dates([r[4] for r in listed]),
            "date_precision": _category([r[5] for r in listed], ["day", "release"]),
            "spine_version": _strings(["2026.1.0"] * len(listed)),
            "_prov": _prov(len(listed)),
        }
    )


CHANGES = ["added", "removed", "renamed", "reparented", "territory_change"]


def change_frame(rows: Iterable[tuple[str, str, dt.date]] = ()) -> pd.DataFrame:
    listed = list(rows)
    return pd.DataFrame(
        {
            "id": _strings([r[0] for r in listed]),
            "change": _category([r[1] for r in listed], CHANGES),
            "effective": _dates([r[2] for r in listed]),
            "source": _strings(["cited"] * len(listed)),
            "note": _strings([None] * len(listed)),
            "_prov": _prov(len(listed)),
        }
    )


def tables(
    regions: Regions,
    links: Iterable[tuple[str, str, str]] = (),
    aliases: Iterable[tuple[str, str, str, dt.date | None]] = (),
    *,
    retired: Mapping[str, dt.date] | None = None,
    started: Mapping[str, dt.date] | None = None,
) -> Tables:
    return Tables(
        region_frame(regions, retired, started),
        relation_frame(regions, links),
        alias_frame(aliases),
    )


def before(
    base: Tables,
    ids: Iterable[Mapping[str, Any]] = (),
    edges: Iterable[tuple[str, str, str | None, str | None, dt.date, str]] = (),
    changes: Iterable[tuple[str, str, dt.date]] | None = None,
) -> Previous:
    return Previous(
        base.region,
        base.relation,
        base.aliases,
        ids_frame(ids),
        edge_frame(edges),
        None if changes is None else change_frame(changes),
        "fixture release",
    )


def run(
    previous: Previous,
    current: Tables,
    *,
    identity: ByCode | ByMembers | None = None,
    ids: Iterable[Mapping[str, Any]] | None = None,
    changes: Iterable[tuple[str, str, dt.date]] = (),
) -> DiffResult:
    return diff(
        previous,
        current,
        identity=identity or ByCode(),
        ids=previous.ids if ids is None else ids_frame(ids),
        changes=change_frame(changes),
        release_date=RELEASE,
        version=VERSION,
    )


def _cell(value: Any) -> Any:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    return value.date() if isinstance(value, pd.Timestamp) else value


def rows(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [{str(k): _cell(v) for k, v in row.items()} for row in frame.to_dict("records")]


def by_id(frame: pd.DataFrame) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in rows(frame)}


def day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def rules(result: DiffResult) -> list[str]:
    return sorted(f.rule for f in result.failures)


# ---------------------------------------------------------------------------- basics


def test_an_unchanged_release_writes_nothing() -> None:
    regions = {"FR": ("France", "XX"), "FR-01": ("Ain", "FR")}
    result = run(before(tables(regions)), tables(regions))
    assert result.ok and result.new_aliases.empty and result.new_edge_changes.empty
    assert set(by_id(result.region)) == {"FR", "FR-01"}
    assert all(r["valid_to"] is None for r in rows(result.region))
    assert len(result.relation) == 2


def test_a_removed_id_is_kept_with_valid_to() -> None:
    """AT-11: the id stays a row, retired at the release date (precision release)."""
    gone = {"FR": ("France", "XX"), "FR-6AE": ("Alsace", "FR"), "FR-67": ("Bas-Rhin", "FR")}
    now = {"FR": ("France", "XX"), "FR-67": ("Bas-Rhin", "FR")}
    result = run(before(tables(gone)), tables(now))
    assert result.ok
    found = by_id(result.region)
    assert found["FR-6AE"]["valid_to"] == day("2026-02-17") and found["FR-6AE"]["name"] == "Alsace"
    assert found["FR-67"]["valid_to"] is None
    assert ("FR-6AE", "FR", "default") in {
        (r["child"], r["parent"], r["relation"]) for r in rows(result.relation)
    }
    assert result.new_edge_changes.empty


def test_a_removed_id_takes_the_day_of_changes_csv() -> None:
    gone = {"FR": ("France", "XX"), "FR-6AE": ("Alsace", "FR")}
    result = run(
        before(tables(gone)),
        tables({"FR": ("France", "XX")}),
        changes=[("FR-6AE", "removed", dt.date(2025, 12, 31))],
    )
    assert result.ok
    assert by_id(result.region)["FR-6AE"]["valid_to"] == day("2025-12-31")


def test_a_retired_id_stays_retired_and_unchanged() -> None:
    old = tables(
        {"FR": ("France", "XX"), "CSHH": ("Czechoslovakia", "XX")},
        retired={"CSHH": dt.date(1993, 6, 15)},
    )
    result = run(before(old), old)
    assert result.ok
    assert by_id(result.region)["CSHH"]["valid_to"] == day("1993-06-15")
    assert result.new_edge_changes.empty


def test_an_added_id_gets_valid_from_and_carries_the_old_valid_from() -> None:
    old = tables({"FR": ("France", "XX")}, started={"FR": dt.date(2020, 1, 1)})
    new = tables({"FR": ("France", "XX"), "FR-01": ("Ain", "FR"), "FR-02": ("Aisne", "FR")})
    result = run(before(old), new, changes=[("FR-02", "added", dt.date(2026, 1, 1))])
    assert result.ok
    found = by_id(result.region)
    assert found["FR-01"]["valid_from"] == day("2026-02-17")
    assert found["FR-02"]["valid_from"] == day("2026-01-01")
    assert found["FR"]["valid_from"] == day("2020-01-01")  # not regenerated upstream
    assert result.new_edge_changes.empty


# --------------------------------------------------------------------------- renames


def test_a_rename_writes_a_former_name(  # AT-13
) -> None:
    old = {"RU": ("Russian Federation", "XX"), "RU-TYU": ("Tjumenskaja oblast'", "RU")}
    new = {"RU": ("Russian Federation", "XX"), "RU-TYU": ("Tyumenskaya oblast'", "RU")}
    result = run(before(tables(old)), tables(new))
    assert result.ok
    (alias,) = rows(result.new_aliases)
    assert (alias["alias"], alias["kind"], alias["id"]) == (
        "Tjumenskaja oblast'",
        "former_name",
        "RU-TYU",
    )
    assert alias["valid_to"] == day("2026-02-17")
    assert alias["source"] == "fixture release name"
    assert alias["_prov"] is None
    assert by_id(result.region)["RU-TYU"]["name"] == "Tyumenskaya oblast'"
    assert result.new_edge_changes.empty
    assert len(result.aliases) == 1


def test_a_rename_takes_the_day_and_source_of_changes_csv() -> None:
    old = {"RU-TYU": ("Old", "RU")}
    new = {"RU-TYU": ("New", "RU")}
    result = run(
        before(tables(old)), tables(new), changes=[("RU-TYU", "renamed", dt.date(2025, 5, 4))]
    )
    assert result.ok
    (alias,) = rows(result.new_aliases)
    assert alias["valid_to"] == day("2025-05-04") and alias["source"] == "cited"


def test_a_name_change_with_a_new_parent_is_a_reuse_of_an_iso_code() -> None:
    old = {"RU-TYU": ("Old", "RU")}
    new = {"RU-TYU": ("New", "XX")}
    result = run(before(tables(old)), tables(new))
    assert rules(result) == ["reuse_unresolvable"]
    assert result.failures[0].ids == ("RU-TYU",)
    assert "'Old'" in result.failures[0].message and "'New'" in result.failures[0].message


def test_an_older_changes_row_never_dates_a_new_rename() -> None:
    old = {"X-1": ("B", "X")}
    new = {"X-1": ("C", "X")}
    earlier = [("X-1", "renamed", dt.date(2024, 1, 1))]
    result = run(before(tables(old), changes=earlier), tables(new), changes=earlier)
    assert result.ok
    assert rows(result.new_aliases)[0]["valid_to"] == day("2026-02-17")


# ------------------------------------------------------------------------ reparents


def test_a_reparent_writes_an_edge_change_with_the_release_date() -> None:  # AT-14
    old = {"FR-ARA": ("A", "FR"), "FR-GES": ("G", "FR"), "FR-01": ("Ain", "FR-ARA")}
    new = {"FR-ARA": ("A", "FR"), "FR-GES": ("G", "FR"), "FR-01": ("Ain", "FR-GES")}
    result = run(before(tables(old)), tables(new))
    assert result.ok and result.new_aliases.empty
    (edge,) = rows(result.new_edge_changes)
    assert (edge["child"], edge["relation"], edge["old_parent"], edge["new_parent"]) == (
        "FR-01",
        "default",
        "FR-ARA",
        "FR-GES",
    )
    assert edge["effective"] == day("2026-02-17") and edge["date_precision"] == "release"
    assert edge["spine_version"] == VERSION
    assert len(result.edge_changes) == 1
    assert {r["parent"] for r in rows(result.relation) if r["child"] == "FR-01"} == {"FR-GES"}


def test_a_reparent_takes_the_day_of_changes_csv() -> None:
    old = {"FR-01": ("Ain", "FR-ARA")}
    new = {"FR-01": ("Ain", "FR-GES")}
    result = run(
        before(tables(old)), tables(new), changes=[("FR-01", "reparented", dt.date(2030, 6, 1))]
    )
    assert result.ok
    (edge,) = rows(result.new_edge_changes)
    assert edge["effective"] == day("2030-06-01") and edge["date_precision"] == "day"


def test_gaining_or_losing_the_last_parent_writes_a_row_with_na() -> None:
    old = {"A": ("A", None), "B": ("B", "X")}
    new = {"A": ("A", "X"), "B": ("B", None)}
    result = run(before(tables(old)), tables(new))
    assert result.ok
    found = {r["child"]: r for r in rows(result.new_edge_changes)}
    assert found["A"]["old_parent"] is None and found["A"]["new_parent"] == "X"
    assert found["B"]["old_parent"] == "X" and found["B"]["new_parent"] is None


def test_previous_edge_changes_are_carried_forward() -> None:
    regions = {"FR-01": ("Ain", "FR-GES")}
    done = [("FR-01", "default", "FR-ARA", "FR-GES", dt.date(2025, 1, 1), "day")]
    result = run(before(tables(regions), edges=done), tables(regions))
    assert result.ok and result.new_edge_changes.empty
    assert len(result.edge_changes) == 1


# ------------------------------------------------------------ reuse and disambiguation


AT12_OLD = {"BR-PI": ("Piauí", "BR"), "BR-MUN:2299998": ("Alpha", "BR-PI")}
AT12_NEW = {"BR-PI": ("Piauí", "BR"), "BR-MUN:2299998": ("Beta", "BR-PI")}
AT12_ROW = disambiguation("BR-MUN:2299998~2031", "BR-MUN", "2299998", "Beta", dt.date(2031, 1, 1))


def test_at12_a_package_rename_without_a_territory_change_is_an_alias() -> None:
    result = run(before(tables(AT12_OLD)), tables(AT12_NEW))
    assert result.ok
    (alias,) = rows(result.new_aliases)
    assert (alias["alias"], alias["id"]) == ("Alpha", "BR-MUN:2299998")


def test_at12_a_territory_change_is_a_reuse_until_ids_csv_resolves_it() -> None:
    territory = [("BR-MUN:2299998", "territory_change", dt.date(2031, 1, 1))]
    failed = run(before(tables(AT12_OLD)), tables(AT12_NEW), changes=territory)
    assert rules(failed) == ["reuse"]
    assert failed.failures[0].ids == ("BR-MUN:2299998",)
    message = failed.failures[0].message
    assert "BR-MUN:2299998" in message and "Alpha" in message and "Beta" in message
    with pytest.raises(DiffError, match="BR-MUN:2299998"):
        failed.raise_for_failures()

    result = run(before(tables(AT12_OLD)), tables(AT12_NEW), ids=[AT12_ROW], changes=territory)
    assert result.ok and result.new_aliases.empty
    found = by_id(result.region)
    assert found["BR-MUN:2299998"]["name"] == "Alpha"
    assert found["BR-MUN:2299998"]["valid_to"] == day("2031-01-01")
    assert found["BR-MUN:2299998~2031"]["name"] == "Beta"
    assert found["BR-MUN:2299998~2031"]["valid_from"] == day("2031-01-01")
    assert found["BR-MUN:2299998~2031"]["valid_to"] is None
    assert found["BR-MUN:2299998~2031"]["parent_id"] == "BR-PI"
    parents = {
        (r["child"], r["parent"]) for r in rows(result.relation) if r["relation"] == "default"
    }
    assert ("BR-MUN:2299998~2031", "BR-PI") in parents and ("BR-MUN:2299998", "BR-PI") in parents
    assert result.new_edge_changes.empty


def test_at12_the_year_of_the_row_must_equal_its_effective_date() -> None:
    territory = [("BR-MUN:2299998", "territory_change", dt.date(2031, 1, 1))]
    wrong = {**AT12_ROW, "effective": dt.date(2032, 1, 1)}
    result = run(before(tables(AT12_OLD)), tables(AT12_NEW), ids=[wrong], changes=territory)
    assert "disambiguation_year" in rules(result)


def test_a_disambiguation_row_needs_the_matching_system_and_key() -> None:
    territory = [("BR-MUN:2299998", "territory_change", dt.date(2031, 1, 1))]
    wrong = {**AT12_ROW, "key": "1"}
    result = run(before(tables(AT12_OLD)), tables(AT12_NEW), ids=[wrong], changes=territory)
    assert "disambiguation_key" in rules(result)


def test_a_disambiguation_row_without_a_reuse_fails() -> None:
    result = run(before(tables(AT12_OLD)), tables(AT12_OLD), ids=[AT12_ROW])
    assert rules(result) == ["disambiguation_unneeded"]


def test_the_release_after_a_disambiguation_is_stable() -> None:
    """Upstream still says 2299998; the standing ~2031 row maps it to the new entity."""
    after = tables(
        {
            "BR-PI": ("Piauí", "BR"),
            "BR-MUN:2299998": ("Alpha", "BR-PI"),
            "BR-MUN:2299998~2031": ("Beta", "BR-PI"),
        },
        retired={"BR-MUN:2299998": dt.date(2031, 1, 1)},
        started={"BR-MUN:2299998~2031": dt.date(2031, 1, 1)},
    )
    result = run(before(after, ids=[AT12_ROW]), tables(AT12_NEW), ids=[AT12_ROW])
    assert result.ok, result.failures
    found = by_id(result.region)
    assert found["BR-MUN:2299998"]["valid_to"] == day("2031-01-01")
    assert found["BR-MUN:2299998~2031"]["valid_from"] == day("2031-01-01")
    assert result.new_aliases.empty and result.new_edge_changes.empty


def test_a_revival_needs_a_changes_row() -> None:
    old = tables(
        {"FR": ("France", "XX"), "FR-6AE": ("Alsace", "FR")},
        retired={"FR-6AE": dt.date(2025, 1, 1)},
    )
    new = tables({"FR": ("France", "XX"), "FR-6AE": ("Alsace", "FR")})
    failed = run(before(old), new)
    assert rules(failed) == ["revived"] and failed.failures[0].ids == ("FR-6AE",)
    revived = run(before(old), new, changes=[("FR-6AE", "added", dt.date(2026, 1, 1))])
    assert revived.ok
    row = by_id(revived.region)["FR-6AE"]
    assert row["valid_to"] is None and row["valid_from"] == day("2026-01-01")


def test_a_retired_id_that_reappears_can_be_a_new_entity() -> None:
    old = tables({"BR-MUN:1": ("Old", "BR-PI")}, retired={"BR-MUN:1": dt.date(2020, 1, 1)})
    new = tables({"BR-MUN:1": ("New", "BR-PI")})
    row = disambiguation("BR-MUN:1~2026", "BR-MUN", "1", "New", dt.date(2026, 3, 1))
    result = run(before(old), new, ids=[row])
    assert result.ok, result.failures
    found = by_id(result.region)
    assert found["BR-MUN:1"]["valid_to"] == day("2020-01-01")  # not retired twice
    assert found["BR-MUN:1~2026"]["valid_from"] == day("2026-03-01")


# ---------------------------------------------------------------- append-only tables


def test_ids_csv_only_grows() -> None:  # AT-16
    regions = {"XX": ("World", None)}
    row_a = {"id": "XAF", "system": "continent", "name": "Africa", "reason": "minted"}
    row_b = {
        "id": "XK",
        "system": "user_assigned",
        "key": "XK",
        "name": "Kosovo",
        "reason": "user_assigned",
    }
    previous = before(tables(regions), ids=[row_a, row_b])

    assert run(previous, tables(regions), ids=[row_a, row_b]).ok
    appended = {"id": "XEU", "system": "continent", "name": "Europe", "reason": "minted"}
    assert run(previous, tables(regions), ids=[row_a, row_b, appended]).ok

    dropped = run(previous, tables(regions), ids=[row_a])
    assert rules(dropped) == ["ids_removed"] and dropped.failures[0].ids == ("XK",)
    for column, value in (("name", "Kosova"), ("system", "world"), ("minted_in", "2027.1.0")):
        changed = run(previous, tables(regions), ids=[row_a, {**row_b, column: value}])
        assert rules(changed) == ["ids_changed"], column


def test_aliases_only_grow() -> None:  # AT-16
    regions = {"FR": ("France", "XX")}
    alias = ("Frankreich", "common_name", "FR", None)
    other = ("Francia", "common_name", "FR", None)
    previous = before(tables(regions, aliases=[alias, other]))

    assert run(previous, tables(regions, aliases=[alias, other])).ok
    assert run(
        previous, tables(regions, aliases=[alias, other, ("Gallia", "common_name", "FR", None)])
    ).ok
    removed = run(previous, tables(regions, aliases=[alias]))
    assert rules(removed) == ["alias_removed"]


def test_an_alias_valid_to_may_only_go_from_na_to_a_date() -> None:
    regions = {"FR": ("France", "XX")}
    ended = dt.date(2025, 1, 1)
    open_alias = ("Old", "alternate_code", "FR", None)
    previous = before(tables(regions, aliases=[open_alias]))
    assert run(previous, tables(regions, aliases=[("Old", "alternate_code", "FR", ended)])).ok

    closed = before(tables(regions, aliases=[("Old", "alternate_code", "FR", ended)]))
    assert rules(run(closed, tables(regions, aliases=[open_alias]))) == ["alias_changed"]
    moved = ("Old", "alternate_code", "FR", dt.date(2026, 1, 1))
    assert rules(run(closed, tables(regions, aliases=[moved]))) == ["alias_changed"]


def test_former_names_and_aliases_of_retired_regions_are_carried_forward() -> None:
    old = tables(
        {"FR": ("France", "XX"), "FR-6AE": ("Alsace", "FR")},
        aliases=[
            ("Elsass", "alternate_code", "FR-6AE", None),
            ("Alsatia", "former_name", "FR", dt.date(2020, 1, 1)),
        ],
    )
    result = run(before(old), tables({"FR": ("France", "XX")}))
    assert result.ok, result.failures
    keys = {(r["alias"], r["kind"], r["id"]) for r in rows(result.aliases)}
    assert keys == {("Elsass", "alternate_code", "FR-6AE"), ("Alsatia", "former_name", "FR")}
    assert result.new_aliases.empty


def test_a_second_rename_back_does_not_repeat_an_alias() -> None:
    old = tables({"X-1": ("B", "X")}, aliases=[("A", "former_name", "X-1", dt.date(2020, 1, 1))])
    new = tables({"X-1": ("A", "X")})
    result = run(before(old), new)
    assert result.ok
    assert [r["alias"] for r in rows(result.aliases)] == ["A", "B"]
    assert [r["alias"] for r in rows(result.new_aliases)] == ["B"]


# ------------------------------------------------------------------------ changes.csv


def test_a_changes_row_that_matches_nothing_fails() -> None:
    regions = {"FR": ("France", "XX"), "FR-01": ("Ain", "FR")}
    for change in ("renamed", "reparented", "removed", "added"):
        result = run(
            before(tables(regions)),
            tables(regions),
            changes=[("FR-01", change, dt.date(2026, 1, 1))],
        )
        assert rules(result) == ["changes_unmatched"], change
        assert result.failures[0].ids == ("FR-01",)


def test_a_territory_change_of_an_unknown_id_matches_nothing() -> None:
    regions = {"FR-01": ("Ain", "FR")}
    result = run(
        before(tables(regions)),
        tables(regions),
        changes=[("FR-99", "territory_change", dt.date(2026, 1, 1))],
    )
    assert rules(result) == ["changes_unmatched"]


def test_a_changes_row_from_an_earlier_release_is_not_unmatched() -> None:
    regions = {"FR-01": ("Ain", "FR")}
    earlier = [("FR-01", "renamed", dt.date(2024, 1, 1))]
    assert run(before(tables(regions), changes=earlier), tables(regions), changes=earlier).ok
    assert rules(run(before(tables(regions), changes=[]), tables(regions), changes=earlier)) == [
        "changes_unmatched"
    ]


def test_every_problem_is_reported_not_just_the_first() -> None:
    old = {"A-1": ("a", "A"), "B:1": ("b", "A")}
    new = {"A-1": ("z", "Z"), "B:1": ("y", "Z")}
    result = run(before(tables(old)), tables(new), changes=[("Q", "removed", dt.date(2026, 1, 1))])
    assert rules(result) == ["changes_unmatched", "reuse", "reuse_unresolvable"]


# ---------------------------------------------------------------------- ByMembers


def members(
    prefix: str, parent: str, numbers: Iterable[int], relation: str = CIR
) -> list[tuple[str, str, str]]:
    return [(f"BR-MUN:{prefix}{n:03d}", parent, relation) for n in numbers]


def municipalities(prefix: str, numbers: Iterable[int], parent: str = "BR-MG") -> Regions:
    return {f"BR-MUN:{prefix}{n:03d}": (f"Municipality {prefix}{n:03d}", parent) for n in numbers}


def cir_world(
    units: Mapping[str, tuple[str, Iterable[int]]], pool: Iterable[int] = range(400)
) -> Tables:
    """Units ``id -> (name, member numbers)`` under ``BR-CE``; municipalities in ``pool``."""
    regions: dict[str, tuple[str, str | None]] = {"BR-CE": ("Ceará", "BR")}
    regions.update(municipalities("1", pool, "BR-CE"))
    links: list[tuple[str, str, str]] = []
    for rid, (name, numbers) in units.items():
        regions[rid] = (name, "BR-CE")
        links += members("1", rid, numbers)
    return tables(regions, links)


def test_at28_new_name_and_new_members_is_a_reuse_not_a_rename() -> None:
    old = cir_world({"BR-CIR:23011": ("11ª Região Sobral", range(12))})
    new = cir_world({"BR-CIR:23011": ("5ª RS Sobral - CE", range(6, 20))})
    failed = run(before(old), new, identity=ByMembers(CIR))
    assert rules(failed) == ["reuse"]
    assert failed.failures[0].ids == ("BR-CIR:23011",)
    assert "11ª Região Sobral" in failed.failures[0].message
    assert "5ª RS Sobral - CE" in failed.failures[0].message
    assert "Jaccard" in failed.failures[0].message

    row = disambiguation(
        "BR-CIR:23011~2026", "BR-CIR", "23011", "5ª RS Sobral - CE", dt.date(2026, 6, 1)
    )
    result = run(before(old), new, identity=ByMembers(CIR), ids=[row])
    assert result.ok, result.failures
    found = by_id(result.region)
    assert found["BR-CIR:23011"]["valid_to"] == day("2026-06-01")
    assert found["BR-CIR:23011"]["name"] == "11ª Região Sobral"
    assert found["BR-CIR:23011~2026"]["name"] == "5ª RS Sobral - CE"
    assert found["BR-CIR:23011~2026"]["valid_from"] == day("2026-06-01")
    assert result.new_aliases.empty
    # the members now point at the new entity: their move is recorded
    moved = {r["child"]: (r["old_parent"], r["new_parent"]) for r in rows(result.new_edge_changes)}
    assert moved["BR-MUN:1006"] == ("BR-CIR:23011", "BR-CIR:23011~2026")
    assert moved["BR-MUN:1000"] == ("BR-CIR:23011", None)
    assert all(r["relation"] == CIR for r in rows(result.new_edge_changes))


def test_at28_the_same_member_set_under_a_new_name_is_a_former_name() -> None:
    old = cir_world({"BR-CIR:23011": ("11ª Região Sobral", range(12))})
    new = cir_world({"BR-CIR:23011": ("5ª RS Sobral - CE", range(12))})
    result = run(before(old), new, identity=ByMembers(CIR))
    assert result.ok
    (alias,) = rows(result.new_aliases)
    assert (alias["alias"], alias["kind"], alias["id"]) == (
        "11ª Região Sobral",
        "former_name",
        "BR-CIR:23011",
    )
    assert result.new_edge_changes.empty


def test_at29_a_municipality_transfer_between_cirs_is_one_edge_change() -> None:
    spu = 63904
    guaxupe_before = [1, 2, 3, 4, 5, 6, 7, spu]  # 8 members; 7 stay: Jaccard 7/8 = 0.875
    guaxupe_after = [1, 2, 3, 4, 5, 6, 7]
    passos_before = [11, 12, 13, 14, 15, 16, 17, 18, 19]  # 9 members; 9/10 = 0.900
    passos_after = [*passos_before, spu]
    pool = [*range(30), spu]
    old = cir_world(
        {"BR-CIR:31002": ("Guaxupé", guaxupe_before), "BR-CIR:31092": ("Passos", passos_before)},
        pool,
    )
    new = cir_world(
        {"BR-CIR:31002": ("Guaxupé", guaxupe_after), "BR-CIR:31092": ("Passos", passos_after)}, pool
    )
    result = run(before(old), new, identity=ByMembers(CIR))
    assert result.ok, result.failures
    assert by_id(result.region)["BR-CIR:31002"]["valid_to"] is None
    assert by_id(result.region)["BR-CIR:31092"]["valid_to"] is None
    (edge,) = rows(result.new_edge_changes)
    assert (edge["child"], edge["relation"], edge["old_parent"], edge["new_parent"]) == (
        f"BR-MUN:1{spu:03d}",
        CIR,
        "BR-CIR:31002",
        "BR-CIR:31092",
    )
    assert result.new_aliases.empty


def test_at29_a_small_region_swapping_one_member_keeps_its_id() -> None:
    """Formiga: 8 members, one swapped (Jaccard 7/9 < 0.8, difference 2, name and parent kept)."""
    old = cir_world({"BR-CIR:31030": ("Formiga", range(8))})
    new = cir_world({"BR-CIR:31030": ("Formiga", [*range(7), 20])})
    result = run(before(old), new, identity=ByMembers(CIR))
    assert result.ok, result.failures
    assert {r["child"] for r in rows(result.new_edge_changes)} == {"BR-MUN:1007", "BR-MUN:1020"}
    renamed = cir_world({"BR-CIR:31030": ("FORMIGA", [*range(7), 20])})
    assert run(before(old), renamed, identity=ByMembers(CIR)).ok  # casefold keeps the clause

    other = cir_world({"BR-CIR:31030": ("Formiga Norte", [*range(7), 20])})
    again = run(before(old), other, identity=ByMembers(CIR))
    assert rules(again) == ["reuse"]  # a new name voids the small-region clause

    two = cir_world({"BR-CIR:31030": ("Formiga", [*range(6), 20, 21])})
    assert rules(run(before(old), two, identity=ByMembers(CIR))) == ["reuse"]  # difference 4


def test_at29_exactly_zero_point_eight_keeps_the_id() -> None:
    old = cir_world({"BR-CIR:31087": ("Four", range(4))})
    at_threshold = cir_world({"BR-CIR:31087": ("Renamed Four", range(5))})  # 4/5 = 0.800
    assert run(before(old), at_threshold, identity=ByMembers(CIR)).ok
    below = cir_world({"BR-CIR:31087": ("Renamed Four", range(6))})  # 4/6
    assert rules(run(before(old), below, identity=ByMembers(CIR))) == ["reuse"]

    big = cir_world({"BR-CIR:31087": ("Big", range(20))})
    just_above = cir_world({"BR-CIR:31087": ("Big 2", [*range(17), 30, 31, 32, 33])})  # 17/24 < .8
    assert rules(run(before(big), just_above, identity=ByMembers(CIR))) == ["reuse"]
    at_limit = cir_world({"BR-CIR:31087": ("Big 2", [*range(20), 30, 31, 32, 33, 34])})  # 20/25
    assert run(before(big), at_limit, identity=ByMembers(CIR)).ok


def test_at29_a_macro_region_at_jaccard_point_three_two_is_a_reuse() -> None:
    """MACSUS 3101: 154 members before, 50 kept and 2 new: 50/156 = 0.32."""
    pool = range(400)
    old_members = members("1", "BR-MACSUS:3101", range(154), MACSUS)
    new_members = members("1", "BR-MACSUS:3101", [*range(50), 300, 301], MACSUS)
    others = members("1", "BR-MACSUS:3115", range(50, 154), MACSUS)

    def world(
        unit_members: list[tuple[str, str, str]], extra: list[tuple[str, str, str]]
    ) -> Tables:
        regions: dict[str, tuple[str, str | None]] = {"BR-MG": ("Minas Gerais", "BR")}
        regions.update(municipalities("1", pool))
        regions["BR-MACSUS:3101"] = ("Sul", "BR-MG")
        if extra:
            regions["BR-MACSUS:3115"] = ("Novo", "BR-MG")
        return tables(regions, unit_members + extra)

    old, new = world(old_members, []), world(new_members, others)
    identity = ByMembers(MACSUS)
    failed = run(before(old), new, identity=identity)
    assert rules(failed) == ["reuse"] and failed.failures[0].ids == ("BR-MACSUS:3101",)
    assert "0.32" in failed.failures[0].message

    row = disambiguation("BR-MACSUS:3101~2024", "BR-MACSUS", "3101", "Sul", dt.date(2024, 1, 1))
    result = run(before(old), new, identity=identity, ids=[row])
    assert result.ok, result.failures
    assert by_id(result.region)["BR-MACSUS:3101"]["valid_to"] == day("2024-01-01")
    assert "BR-MACSUS:3101~2024" in by_id(result.region)


def test_a_unit_without_members_falls_back_to_code_identity() -> None:
    old = cir_world({"BR-CIR:1": ("A", [])})
    new = cir_world({"BR-CIR:1": ("B", [])})
    result = run(before(old), new, identity=ByMembers(CIR))
    assert result.ok and len(result.new_aliases) == 1


def test_a_removed_unit_is_retired_and_its_members_are_reassigned() -> None:
    old = cir_world({"BR-CIR:1": ("A", range(2)), "BR-CIR:2": ("B", range(2, 12))})
    new = cir_world({"BR-CIR:2": ("B", range(12))})
    result = run(before(old), new, identity=ByMembers(CIR))
    assert result.ok, result.failures
    assert by_id(result.region)["BR-CIR:1"]["valid_to"] == day("2026-02-17")
    assert {(r["child"], r["new_parent"]) for r in rows(result.new_edge_changes)} == {
        ("BR-MUN:1000", "BR-CIR:2"),
        ("BR-MUN:1001", "BR-CIR:2"),
    }


# ---------------------------------------------------------------------------- units


def test_views_refuse_a_relation_that_is_not_a_partition() -> None:
    edges = [
        {"child": "A", "parent": "P", "relation": "default"},
        {"child": "A", "parent": "Q", "relation": "default"},
    ]
    with pytest.raises(ValueError, match="not a partition"):
        View([{"id": "A", "name": "a"}], edges, ["default"])


def test_view_reads_names_parents_and_members() -> None:
    edges = [
        {"child": "A", "parent": "P", "relation": CIR},
        {"child": "B", "parent": "P", "relation": CIR},
    ]
    view = View([{"id": "P", "name": "p"}], edges, ["default", CIR])
    assert view.name("P") == "p" and view.name("Z") is None
    assert view.parent("A", CIR) == "P" and view.parent("A") is None
    assert view.members("P", CIR) == frozenset({"A", "B"}) and view.members("Z", CIR) == frozenset()


def test_the_precision_is_day_with_a_row_and_release_without() -> None:
    old = {"A-1": ("a", "P"), "A-2": ("b", "P")}
    new = {"A-1": ("a", "Q"), "A-2": ("b", "Q")}
    result = run(
        before(tables(old)), tables(new), changes=[("A-1", "reparented", dt.date(2026, 1, 5))]
    )
    found = {r["child"]: r for r in rows(result.new_edge_changes)}
    assert (found["A-1"]["date_precision"], found["A-2"]["date_precision"]) == ("day", "release")


def test_duplicate_current_ids_are_a_caller_bug() -> None:
    regions = {"A-1": ("a", "P")}
    dup = Tables(
        pd.concat([region_frame(regions)] * 2, ignore_index=True),
        relation_frame(regions),
        alias_frame(),
    )
    with pytest.raises(ValueError, match="twice"):
        run(before(tables(regions)), dup)


def test_the_result_keeps_the_dtypes_of_the_inputs() -> None:
    old = {"A-1": ("a", "P")}
    new = {"A-1": ("b", "P"), "A-2": ("c", "P")}
    result = run(before(tables(old)), tables(new))
    inputs = tables(new)
    assert dict(result.region.dtypes) == dict(inputs.region.dtypes)
    assert dict(result.relation.dtypes) == dict(inputs.relation.dtypes)
    assert dict(result.aliases.dtypes) == dict(inputs.aliases.dtypes)
    assert dict(result.edge_changes.dtypes) == dict(edge_frame().dtypes)
    assert list(result.region.columns) == list(inputs.region.columns)
