"""Regions: which operators a query may see.

Halte keeps every network in the same DuckDB tables, tagged by the
``operator`` column. A region groups the operators of one metro area so a
Cape Town search never joins a Johannesburg stop. This matters because trips
are joined by stop *name*, and names repeat between cities (both Cape Town and
Johannesburg have a "Civic Centre").

Every SQL filter on ``operator`` goes through :func:`operator_clause`, which
always emits an explicit ``operator IN (...)`` list. The historical network
value ``"both"`` means "every operator in the active region", never "no
filter".

This module has no third-party imports so both the FastAPI app and the
root-level modules (journey.py, system_map.py, the Streamlit app) can use it.
"""
from __future__ import annotations

from typing import Iterable, Optional, Union

# Region slug -> operators in that region, in display order.
REGIONS: dict[str, tuple[str, ...]] = {
    "cape-town": ("myciti", "uct", "metrorail"),
    "gauteng": ("reavaya", "areyeng"),
}

DEFAULT_REGION = "cape-town"

REGION_LABELS: dict[str, str] = {
    "cape-town": "Cape Town",
    "gauteng": "Gauteng",
}

OPERATOR_LABELS: dict[str, str] = {
    "myciti": "MyCiTi",
    "uct": "UCT",
    "metrorail": "Metrorail",
    "reavaya": "Rea Vaya",
    "areyeng": "A Re Yeng",
}

# Route ids are joined across tables on route_id alone, so operators whose
# published route names could collide with MyCiTi's (T1 vs T01, C1, F1 ...)
# must store prefixed ids. MyCiTi and UCT predate this rule.
ROUTE_ID_PREFIXES: dict[str, str] = {
    "metrorail": "MR-",
    "reavaya": "RV-",
    "areyeng": "ARY-",
}

# Every operator, Cape Town first: the order of the network filter values.
ALL_OPERATORS: tuple[str, ...] = tuple(
    op for ops in REGIONS.values() for op in ops
)

# "both" is the historical value for "every network" and stays for old links.
EVERY_NETWORK = "both"

Operators = Union[str, Iterable[str], None]


def region_for(operator: Optional[str]) -> Optional[str]:
    """The region an operator belongs to, or None for unknown or "both"."""
    for region, ops in REGIONS.items():
        if operator in ops:
            return region
    return None


def normalise_region(region: Optional[str], operator: Optional[str] = None) -> str:
    """A valid region slug.

    An explicit valid *region* wins. Otherwise a specific *operator* implies
    its own region (so ``?operator=reavaya`` links work without
    ``region=``). Anything else falls back to :data:`DEFAULT_REGION`.
    """
    if region in REGIONS:
        return region  # type: ignore[return-value]
    return region_for(operator) or DEFAULT_REGION


def resolve_operators(operator: Operators = EVERY_NETWORK,
                      region: Optional[str] = None) -> tuple[str, ...]:
    """The exact operators a query may read.

    Args:
        operator: ``"both"`` (every network in the region), one operator tag,
            or an iterable of tags (already resolved; returned as a tuple).
        region: region slug; ``None`` or unknown means the operator's own
            region, else :data:`DEFAULT_REGION`.

    A specific operator from a different region than *region* resolves to
    the region's own operators, so a stale ``operator`` can never pull another
    city's rows into a search. Unknown operators also resolve to the region.
    """
    if operator is not None and not isinstance(operator, str):
        ops = tuple(operator)
        return ops if ops else REGIONS[normalise_region(region)]
    reg = normalise_region(region, operator)
    if operator in REGIONS[reg]:
        return (operator,)  # type: ignore[return-value]
    return REGIONS[reg]


def operator_clause(operators: Operators = EVERY_NETWORK,
                    region: Optional[str] = None,
                    column: str = "operator",
                    keyword: str = "AND") -> tuple[str, list[str]]:
    """SQL fragment and parameters restricting *column* to the resolved operators.

    >>> operator_clause("both", "cape-town")
    ("AND operator IN (?, ?, ?)", ['myciti', 'uct', 'metrorail'])

    *keyword* is ``"AND"`` or ``"WHERE"``; *column* may be qualified
    (``"d.operator"``). The column name is code, never user input.
    """
    ops = resolve_operators(operators, region)
    marks = ", ".join("?" for _ in ops)
    return f"{keyword} {column} IN ({marks})", list(ops)


def network_options(region: str) -> list[tuple[str, str]]:
    """(value, label) pairs for the network filter in *region*, "All" first."""
    reg = normalise_region(region)
    return [(EVERY_NETWORK, "All")] + [
        (op, OPERATOR_LABELS[op]) for op in REGIONS[reg]
    ]


def check_route_id(operator: str, route_id: str) -> None:
    """Raise ValueError if *route_id* lacks its operator's required prefix."""
    prefix = ROUTE_ID_PREFIXES.get(operator)
    if prefix and not str(route_id).startswith(prefix):
        raise ValueError(
            f"{operator} route_id {route_id!r} must start with {prefix!r} "
            "so it cannot collide with another network's route ids"
        )
