"""Refresh each network on its own and keep the ones that pass the guard.

The weekly refresh used to scrape every network into one database and
refuse the lot when any one of them came back short, so a flaky MyCiTi page
also held back good UCT and Metrorail data. This script works one network at
a time, starting from the current database:

1. copy the database to a scratch directory,
2. run ``run_etl.py --<network>`` against the copy (scrape, load, export),
3. compare that network's routes and departures with the committed snapshot
   (tools/check_snapshot.py rules, --allow-loss honoured),
4. keep it (the copy becomes the database and its snapshot is copied into
   data/snapshot) or refuse it and leave the previous data in place.

It writes a Markdown report of what was kept and refused, with before and
after counts, and the kept networks as ``accepted=...`` to $GITHUB_OUTPUT.

Usage:
    python tools/refresh_networks.py BEFORE_SNAPSHOT_DIR --report FILE
        [--db data/myciti.duckdb] [--work DIR] [--allow-loss OPERATOR ...]
        [--networks myciti,uct,metrorail,cput]

Exit status 0 when the run finished (even if networks were refused); 2 on
bad arguments.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

# pylint: disable=wrong-import-position
from fastapi_app.config import OPERATORS  # noqa: E402
from tools.check_snapshot import comparison, counts, problems  # noqa: E402

DEFAULT_DB = REPO / "data" / "myciti.duckdb"
SNAPSHOT = REPO / "data" / "snapshot"


@dataclass
class Outcome:
    """What happened to one network."""

    operator: str
    accepted: bool
    reason: str = ""
    table: list[str] = field(default_factory=list)


def run_etl(operator: str, db_path: Path) -> subprocess.CompletedProcess:
    """Run the ETL for one network against *db_path* (default: run_etl.py)."""
    return subprocess.run(
        [sys.executable, str(REPO / "run_etl.py"), f"--{operator}", "--db", str(db_path)],
        cwd=REPO, check=False, capture_output=True, text=True,
    )


def refresh_one(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    operator: str,
    db_path: Path,
    before: Path,
    work: Path,
    allow_loss: set[str],
    etl=run_etl,
) -> Outcome:
    """Scrape and check one network on a copy of *db_path*; keep it if it passes."""
    scratch = work / operator
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    candidate = scratch / db_path.name
    shutil.copy2(db_path, candidate)

    result = etl(operator, candidate)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    candidate_snapshot = scratch / "snapshot"
    if result.returncode != 0 or not (candidate_snapshot / "routes.parquet").exists():
        return Outcome(operator, False, f"scrape or load failed (exit {result.returncode})")

    old, new = counts(before), counts(candidate_snapshot)
    table = comparison(old, new, only=operator)
    bad = problems(old, new, allow_loss, only=operator)
    if bad:
        return Outcome(operator, False, "lost more than 10%: " + "; ".join(bad), table)

    shutil.copy2(candidate, db_path)
    for parquet in candidate_snapshot.glob("*.parquet"):
        shutil.copy2(parquet, SNAPSHOT / parquet.name)
    note = " (allowed to shrink)" if operator in allow_loss else ""
    return Outcome(operator, True, "passed" + note, table)


def report(outcomes: list[Outcome]) -> str:
    """Markdown summary for the run summary and the pull request body."""
    kept = [o for o in outcomes if o.accepted]
    refused = [o for o in outcomes if not o.accepted]
    lines = ["Updated: " + (", ".join(o.operator for o in kept) or "none")]
    if refused:
        lines.append("")
        lines.append("Refused (previous data kept):")
        lines.extend(f"- {o.operator}: {o.reason}" for o in refused)
    lines += ["", "Routes and departures per network (before -> after):", "", "```"]
    for outcome in outcomes:
        lines.extend(outcome.table or [f"{outcome.operator:10} (no new snapshot)"])
    lines.append("```")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    """Refresh every network, write the report, return the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("before", type=Path, help="committed snapshot directory")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--work", type=Path, default=None)
    parser.add_argument("--allow-loss", metavar="OPERATOR", action="append", default=[])
    parser.add_argument("--networks", default=",".join(OPERATORS))
    args = parser.parse_args(argv[1:])

    networks = [n for n in args.networks.split(",") if n]
    unknown = (set(networks) | set(args.allow_loss)) - set(OPERATORS)
    if unknown:
        print(f"Unknown network(s): {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2

    work = args.work or Path(tempfile.mkdtemp(prefix="refresh-"))
    outcomes = [
        refresh_one(op, args.db, args.before, work, set(args.allow_loss)) for op in networks
    ]
    text = report(outcomes)
    args.report.write_text(text, encoding="utf-8")
    print(text)

    accepted = ",".join(o.operator for o in outcomes if o.accepted)
    refused = ",".join(o.operator for o in outcomes if not o.accepted)
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"accepted={accepted}\nrefused={refused}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
