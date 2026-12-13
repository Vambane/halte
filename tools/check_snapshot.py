"""Guard a timetable refresh: compare a new snapshot with the committed one.

The MyCiTi downloads page is flaky (it has listed 40 routes instead of 47),
so a scrape on a bad day can quietly lose routes. This refuses a snapshot in
which any network lost more than MAX_LOSS of its routes or departures.

Usage:
    python tools/check_snapshot.py OLD_SNAPSHOT_DIR NEW_SNAPSHOT_DIR
        [--only OPERATOR] [--allow-loss OPERATOR ...]

--only limits the check to one network (the per-network refresh checks each
network on its own). --allow-loss accepts a smaller timetable for a network
on purpose, e.g. a holiday timetable with fewer trips; repeat it for more
than one network.

On refusal, when $GITHUB_STEP_SUMMARY is set (GitHub Actions), the comparison
is also written to the run summary.

Exit status 0 when the new snapshot is safe to propose, 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import duckdb

MAX_LOSS = 0.10  # refuse if a network lost more than 10%


def counts(snapshot: Path) -> dict[tuple[str, str], int]:
    """(operator, 'routes'|'departures') -> count for one snapshot directory."""
    con = duckdb.connect()
    out: dict[tuple[str, str], int] = {}
    try:
        for table, what in (("routes", "COUNT(DISTINCT route_id)"), ("departures", "COUNT(*)")):
            path = snapshot / f"{table}.parquet"
            if not path.exists():
                continue
            rows = con.execute(
                f"SELECT operator, {what} FROM read_parquet(?) GROUP BY operator", [str(path)]
            ).fetchall()
            for operator, n in rows:
                out[(operator, table)] = n
    finally:
        con.close()
    return out


def problems(
    old: dict[tuple[str, str], int],
    new: dict[tuple[str, str], int],
    allow_loss: frozenset[str] | set[str] = frozenset(),
    only: str | None = None,
) -> list[str]:
    """Human-readable reasons to refuse the new snapshot (empty list = fine).

    Networks in *allow_loss* may shrink without limit; with *only*, other
    networks are not checked.
    """
    found = []
    for key, before in sorted(old.items()):
        operator, table = key
        if operator in allow_loss or (only and operator != only):
            continue
        after = new.get(key, 0)
        if before and after < before * (1 - MAX_LOSS):
            found.append(f"{operator} {table}: {before} -> {after}")
    return found


def comparison(
    old: dict[tuple[str, str], int],
    new: dict[tuple[str, str], int],
    only: str | None = None,
) -> list[str]:
    """One line per (operator, table): before -> after."""
    keys = sorted(k for k in set(old) | set(new) if not only or k[0] == only)
    return [f"{k[0]:10} {k[1]:11} {old.get(k, 0):>8} -> {new.get(k, 0):>8}" for k in keys]


def write_step_summary(table: list[str], refused: list[str]) -> None:
    """Append the comparison to the GitHub Actions run summary, if any."""
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        return
    with open(summary, "a", encoding="utf-8") as fh:
        fh.write("### Timetable snapshot refused\n\n")
        fh.write("Routes and departures per network (before -> after):\n\n```\n")
        fh.write("\n".join(table) + "\n```\n\n")
        for line in refused:
            fh.write(f"- Lost more than {MAX_LOSS:.0%}: {line}\n")
        fh.write("\n")


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("old", type=Path, help="committed snapshot directory")
    parser.add_argument("new", type=Path, help="new snapshot directory")
    parser.add_argument("--only", metavar="OPERATOR", help="check one network only")
    parser.add_argument(
        "--allow-loss", metavar="OPERATOR", action="append", default=[],
        help="accept a smaller timetable for this network (repeatable)",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Print a comparison table and return the exit status."""
    args = _parse(argv[1:])
    old, new = counts(args.old), counts(args.new)
    table = comparison(old, new, args.only)
    for line in table:
        print(line)
    bad = problems(old, new, set(args.allow_loss), args.only)
    for line in bad:
        print(f"REFUSED: lost more than {MAX_LOSS:.0%}: {line}")
    for operator in args.allow_loss:
        print(f"Allowed to shrink: {operator}")
    if bad:
        write_step_summary(table, bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
