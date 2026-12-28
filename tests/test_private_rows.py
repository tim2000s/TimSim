"""No measurement JSON names the Trio table or holds the block of rows per person (issue 57)."""
from pathlib import Path

MEASUREMENTS = Path(__file__).resolve().parents[1] / "docs" / "measurements"


def test_no_measurement_names_the_trio_table_or_the_block():
    hits = [str(p.relative_to(MEASUREMENTS)) for p in MEASUREMENTS.rglob("*.json")
            if any(s in p.read_text() for s in ("oref_v5", "real_per_user"))]
    assert not hits, hits
