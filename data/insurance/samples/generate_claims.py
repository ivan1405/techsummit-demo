"""Regenerate the fictional carrier claims upload using keys from the demo lake."""

import csv
import json
import random
from pathlib import Path


def generate(gold: Path) -> list[dict]:
    rng = random.Random(202409)
    with (gold / "dim_agency.csv").open(newline="") as source:
        regions = {r["agency_id"]: r["region"] for r in csv.DictReader(source)}
    storm_keys, routine_keys = set(), set()
    with (gold / "fact_revenue_monthly.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            period, agency, carrier, line = (
                row[field] for field in ("period", "agency_id", "carrier_id", "sub_line_code")
            )
            if not carrier or not period.startswith("2024-"):
                continue
            key = period, agency, carrier, line
            if regions[agency] == "Southeast" and period == "2024-09" and line == "PL-HOME":
                storm_keys.add(key)
            elif regions[agency] != "Southeast" and line in {"PL-HOME", "PL-AUTO"}:
                routine_keys.add(key)

    first = ("Avery", "Jamie", "Morgan", "Riley", "Jordan", "Casey")
    last = ("Alder", "Brook", "Cedar", "Vale", "Reed", "Wren")
    rows = []
    for i, (period, agency, carrier, line) in enumerate(
        rng.sample(sorted(storm_keys), 8) + rng.sample(sorted(routine_keys), 8), start=1
    ):
        storm = i <= 8
        paid = rng.randrange(8_000, 70_000, 100) if storm else rng.randrange(800, 9_000, 100)
        reserve = rng.randrange(2_000, 35_000, 100) if storm else 0
        rows.append({
            "claim_id": f"CLM-2024-{i:03}",
            "period": period,
            "agency_id": agency,
            "carrier_id": carrier,
            "sub_line_code": line,
            "contact_name": f"{rng.choice(first)} {rng.choice(last)}",
            "cause_of_loss": "Storm / wind" if storm else "Collision" if line == "PL-AUTO" else "Water damage",
            "cat_event_code": "DEMO-SEP24-STORM" if storm else None,
            "claim_status": "Open" if reserve else "Closed",
            "paid_usd": paid,
            "case_reserve_usd": reserve,
        })
    return rows + [rows[0]]


if __name__ == "__main__":
    samples = Path(__file__).resolve().parent
    claims = generate(samples.parent / "gold")
    (samples / "carrier_claims_2024.json").write_text(json.dumps(claims, indent=2) + "\n", encoding="utf-8")
