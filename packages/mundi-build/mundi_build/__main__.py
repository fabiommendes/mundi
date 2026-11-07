"""Command line entry.

``python -m mundi_build cache clean [--provider NAME]`` empties the sources cache.
``python -m mundi_build sources sniff FILE`` prints the ``encoding``, ``separator`` and
``quoting`` lines to paste into the file's ``sources.toml`` entry.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from mundi_build import sources


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the exit code."""
    parser = argparse.ArgumentParser(prog="mundi-build")
    commands = parser.add_subparsers(dest="command", required=True)
    cache = commands.add_parser("cache", help="manage the downloaded-sources cache")
    actions = cache.add_subparsers(dest="action", required=True)
    clean = actions.add_parser("clean", help="remove cached sources")
    clean.add_argument("--provider", help="only remove this provider's folder")
    listing = commands.add_parser("sources", help="help with sources.toml entries")
    sub = listing.add_subparsers(dest="action", required=True)
    sniff = sub.add_parser("sniff", help="print the sniffed format of a file as TOML lines")
    sniff.add_argument("file", help="the downloaded text file")
    args = parser.parse_args(argv)
    if args.command == "sources":
        try:
            print(sources.sniff_toml_lines(args.file))
        except OSError as exc:
            print(f"error: {exc}")
            return 1
        return 0
    try:
        sources.clean_cache(args.provider)
    except sources.SourceError as exc:
        print(f"error: {exc}")
        return 1
    where = sources.cache_dir() / args.provider if args.provider else sources.cache_dir()
    print(f"cleaned {where}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
