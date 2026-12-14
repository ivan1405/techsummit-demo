import csv
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "raw/trial_balances/tb_monthly_submissions_ytd.csv"


def generate():
    with SOURCE.open(newline="") as source:
        reader = csv.DictReader(source)
        rows = {(r["period"], r["local_account"]): r for r in reader if r["submitter_code"] == "SUTTON-039"}
        fields = reader.fieldnames
    with (ROOT / "br039_nov_2026_trial_balance.csv").open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for _, code in sorted(k for k in rows if k[0] == "2026-10"):
            october = rows["2026-10", code]
            september = rows["2026-09", code]
            values = {}
            for col in ("ytd_debit", "ytd_credit"):
                previous = Decimal(october[col])
                increment = previous - Decimal(september[col])
                values[col] = f"{previous + increment * Decimal('1.04'):.2f}"
            writer.writerow({**october, "period": "2026-11", **values})


if __name__ == "__main__":
    generate()
