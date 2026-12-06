"""Shared test fixtures.

A small, fixed dataset keeps API and search tests independent of the real
procedure content, so editing data/procedures.json can't break them.
"""

import pytest

from backend.models import Procedure
from backend.repository import InMemoryProcedureRepository


def make(id, title, category, severity, symptom, keywords, escalate_to="On-call network engineer"):
    return Procedure(
        id=id,
        title=title,
        category=category,
        severity=severity,
        symptom=symptom,
        keywords=keywords,
        checks=["Check one thing."],
        resolution=["Fix it.", "Follow-up: confirm."],
        escalate_if=["It is still broken.", "Include: what you saw."],
        escalate_to=escalate_to,
    )


# Ids rb-9 and rb-10 check numeric (not string) ordering.
# For q="bgp": rb-1 hits title+keywords (5), rb-10 keywords only (2),
# rb-2 symptom only (1); rb-9 has no hit.
FIXTURE = [
    make("rb-10", "Route Leak to Provider", "Routing", "Critical", "Unexpected prefixes are advertised.", ["bgp", "prefix"]),
    make("rb-1", "BGP Session Down", "Routing", "High", "The peer stays idle after a reset.", ["bgp", "peer"]),
    make("rb-2", "Port Errors on Uplink", "Switching", "Medium", "CRC errors grow on the bgp uplink port.", ["crc", "port"]),
    make("rb-9", "Multicast Loss", "Switching", "TBD", "A monitor goes blind.", ["multicast"], escalate_to="TBD"),
]


@pytest.fixture
def repo():
    return InMemoryProcedureRepository(FIXTURE)


ORACLE_VARIABLES = ("RUNBOOK_DB_USER", "RUNBOOK_DB_PASSWORD", "RUNBOOK_DB_DSN")


def oracle_enabled() -> bool:
    import os

    return all(os.environ.get(name, "").strip() for name in ORACLE_VARIABLES)


def pytest_collection_modifyitems(config, items):
    """Skip tests marked `oracle` unless all three database variables are set."""
    if oracle_enabled():
        return
    skip = pytest.mark.skip(reason="Oracle tests need RUNBOOK_DB_USER, RUNBOOK_DB_PASSWORD and RUNBOOK_DB_DSN")
    for item in items:
        if "oracle" in item.keywords:
            item.add_marker(skip)
