"""Write the committed baseline of the first spine release: ISO 3166-2 as in pycountry 24.6.1.

The first release has no previous spine release to diff against (REQ-51), so it diffs
against this file: one row per ISO 3166-2 subdivision of the pinned pycountry 24.6.1,
with the columns ``code``, ``name``, ``parent`` and ``type``. Countries are not listed
because no country was renamed between pycountry 24.6.1 and 26.2.16.

One uv lock cannot pin two pycountry versions, so this script runs once, in a throwaway
environment, and its output is committed. Neither ``r2 check`` nor ``prepare.py`` runs
it, and it imports nothing from the workspace::

    uv run --no-project --with pycountry==24.6.1 python packages/mundi-spine/build/make_baseline.py

Format: UTF-8, NFC, LF, sorted by ``code``, ``\\N`` for a missing parent (the same
convention as the codec of ``mundi_build``). ``config.toml`` pins the SHA-256 of the file.
"""

import csv
import sys
import unicodedata
from pathlib import Path

PYCOUNTRY_VERSION = "24.6.1"
OUTPUT = Path(__file__).resolve().parent / "baseline" / f"pycountry-{PYCOUNTRY_VERSION}.csv"
NULL = "\\N"


def main() -> int:
    import pycountry  # pyright: ignore[reportMissingImports]

    version = str(getattr(pycountry, "__version__", ""))
    if version != PYCOUNTRY_VERSION:
        print(f"make_baseline: pycountry {PYCOUNTRY_VERSION} is pinned, found {version!r}")
        return 1
    rows: list[tuple[str, str, str, str]] = []
    for sub in pycountry.subdivisions:
        parent = getattr(sub, "parent_code", None)
        name = unicodedata.normalize("NFC", str(sub.name))
        if "\\" in name or "\n" in name or "\r" in name:
            print(f"make_baseline: {sub.code}: the name {name!r} needs escaping")
            return 1
        rows.append((str(sub.code), name, NULL if parent is None else str(parent), str(sub.type)))
    rows.sort()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["code", "name", "parent", "type"])
        writer.writerows(rows)
    print(f"{OUTPUT}: {len(rows)} subdivisions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
