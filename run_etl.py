"""
run_etl.py — Multi-Operator ETL Runner
========================================
One-command pipeline for scraping and loading timetable data from
MyCiTi, UCT shuttle, Metrorail and/or CPUT into data/myciti.duckdb.

Usage:
    python3 run_etl.py                # scrape + load MyCiTi only (default)
    python3 run_etl.py --uct          # scrape + load UCT only
    python3 run_etl.py --metrorail    # load Metrorail Western Cape only
    python3 run_etl.py --metrorail --offline  # Metrorail from data/metrorail_raw/
    python3 run_etl.py --cput         # load CPUT shuttle (from static JSON)
    python3 run_etl.py --all          # scrape + load every operator
    python3 run_etl.py --uct --offline  # UCT from cached PDFs
    python3 run_etl.py --inspect      # show what's in the DB
"""

import argparse
import logging
import sys
from pathlib import Path

import duckdb

# Make the project root importable before the etl imports
sys.path.insert(0, str(Path(__file__).parent))

# pylint: disable=wrong-import-position
from etl.load_db import DB_PATH, inspect, load

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def _run_myciti(db_path: Path) -> None:
    """Scrape and load MyCiTi timetables."""
    from etl.scrape_myciti import (  # pylint: disable=import-outside-toplevel
        scrape_all as scrape_myciti,
    )

    log.info("=== MyCiTi ETL ===")
    data = scrape_myciti()

    total_records = sum(len(v) for v in data.values())
    if total_records == 0:
        log.error(
            "MyCiTi scrape returned no data.\n"
            "  • Check your internet connection.\n"
            "  • Make sure myciti.org.za is accessible from your machine.\n"
            "  • The website structure may have changed — update selectors in "
            "etl/scrape_myciti.py."
        )
        return

    load(data, db_path, operator="myciti")


def _run_uct(db_path: Path, offline: bool = False) -> None:
    """Scrape and load UCT shuttle timetables."""
    from etl.scrape_uct import scrape_all as scrape_uct  # pylint: disable=import-outside-toplevel

    log.info("=== UCT Shuttle ETL ===")
    data = scrape_uct(offline=offline)

    # The 'inconsistencies' key is informational — not loaded into the DB
    inconsistencies = data.pop("inconsistencies", [])

    total_records = sum(len(v) for v in data.values())
    if total_records == 0:
        log.error(
            "UCT scrape returned no data.\n"
            "  • Check your internet connection, or use --offline.\n"
            "  • If uct.ac.za is blocked, save HTML/PDFs to data/uct_raw/ first."
        )
        return

    load(data, db_path, operator="uct")

    if inconsistencies:
        log.info(f"UCT data inconsistencies logged: {len(inconsistencies)}")


def _run_cput(db_path: Path) -> None:
    """Load CPUT shuttle timetables from static JSON (data/cput_timetables.json)."""
    from etl.scrape_cput import scrape_all as scrape_cput  # pylint: disable=import-outside-toplevel

    log.info("=== CPUT Shuttle ETL ===")
    data = scrape_cput()

    inconsistencies = data.pop("inconsistencies", [])

    total_records = sum(len(v) for v in data.values())
    if total_records == 0:
        log.error(
            "CPUT load returned no data.\n"
            "  • Check that data/cput_timetables.json exists and is valid JSON."
        )
        return

    load(data, db_path, operator="cput")

    if inconsistencies:
        log.info(f"CPUT data inconsistencies logged: {len(inconsistencies)}")


def _run_metrorail(db_path: Path, offline: bool = False) -> None:
    """Load Metrorail Western Cape timetables (see etl/scrape_metrorail.py)."""
    from etl.scrape_metrorail import (  # pylint: disable=import-outside-toplevel
        scrape_all as scrape_metrorail,
    )

    log.info("=== Metrorail ETL ===")
    try:
        data = scrape_metrorail(offline=offline)
    except (OSError, ValueError, KeyError) as exc:
        log.error(
            "Metrorail load failed: %s\n"
            "  • Check that raw.githubusercontent.com is reachable, or\n"
            "  • re-run with --offline once data/metrorail_raw/ has a cached export.",
            exc,
        )
        return
    if not data["departures"]:
        log.error("Metrorail export contained no departures; nothing loaded.")
        return
    load(data, db_path, operator="metrorail")


def _refresh_stop_blocks(db_path: Path) -> None:
    """Put load shedding blocks on stops.ls_block, then re-export the snapshot.

    Runs after the timetable loads, so the exported stops.parquet carries
    ls_block. With the CCT polygon file present the block mapping is rebuilt;
    without it the blocks already in the database (stop_blocks) are applied
    again, because a load replaces an operator's stops rows.
    """
    # pylint: disable-next=import-outside-toplevel
    from etl.build_stop_blocks import AREAS_PATH, apply_blocks, build
    from etl.load_db import export_snapshot  # pylint: disable=import-outside-toplevel

    if not db_path.exists():
        return
    if AREAS_PATH.exists():
        build(db_path)
    else:
        log.warning(
            "%s not found: reusing the stop blocks already in the database. "
            "See etl/build_stop_blocks.py for the source.", AREAS_PATH.name,
        )
    con = duckdb.connect(str(db_path))
    try:
        with_block = apply_blocks(con)
        if with_block:
            log.info("stops.ls_block set on %d stop rows.", with_block)
        else:
            log.warning("No stop blocks available; stops.parquet has no ls_block values.")
        export_snapshot(con, db_path)
    finally:
        con.close()


def main() -> None:
    """Parse args and run the ETL pipeline."""
    parser = argparse.ArgumentParser(
        description="Multi-operator ETL — scrape & load into DuckDB"
    )
    parser.add_argument(
        "--inspect", action="store_true",
        help="Skip scraping; just inspect the current DB contents.",
    )
    parser.add_argument(
        "--db", type=str, default=str(DB_PATH),
        help=f"Path to DuckDB file (default: {DB_PATH})",
    )
    parser.add_argument(
        "--uct", action="store_true",
        help="Run UCT shuttle ETL (instead of MyCiTi).",
    )
    parser.add_argument(
        "--metrorail", action="store_true",
        help="Run Metrorail Western Cape ETL only.",
    )
    parser.add_argument(
        "--cput", action="store_true",
        help="Load CPUT shuttle timetables from static JSON (data/cput_timetables.json).",
    )
    parser.add_argument(
        "--all", action="store_true", dest="run_all",
        help="Run ETL for all operators (MyCiTi + UCT + Metrorail + CPUT).",
    )
    parser.add_argument(
        "--offline", action="store_true",
        help="UCT / Metrorail: use cached sources in data/uct_raw/ or "
             "data/metrorail_raw/ instead of fetching.",
    )
    args = parser.parse_args()

    db_path = Path(args.db)

    if args.inspect:
        if not db_path.exists():
            log.error(f"Database not found at {db_path}. Run without --inspect first.")
            sys.exit(1)
        inspect(db_path)
        return

    log.info("Starting ETL pipeline …")
    log.info(f"Target database: {db_path}")

    # Determine which operators to run
    if args.run_all:
        _run_myciti(db_path)
        _run_uct(db_path, offline=args.offline)
        _run_metrorail(db_path, offline=args.offline)
        _run_cput(db_path)
    elif args.metrorail:
        _run_metrorail(db_path, offline=args.offline)
    elif args.uct:
        _run_uct(db_path, offline=args.offline)
    elif args.cput:
        _run_cput(db_path)
    else:
        # Default: MyCiTi only (backwards compatible)
        _run_myciti(db_path)

    _refresh_stop_blocks(db_path)

    # Print summary
    inspect(db_path)

    log.info("ETL pipeline finished.")


if __name__ == "__main__":
    main()
