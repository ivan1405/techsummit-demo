"""Extract the synthetic Kendrick identity links from the delivered fixture's ID convention."""

import csv
from pathlib import Path

COMPANY = "PCY1170"
PERIOD = "2026-06"
ROOT = Path(__file__).resolve().parents[1]


def generate():
    with (ROOT / "raw/paycor/employees.csv").open(newline="") as source:
        employees = [row for row in csv.DictReader(source) if row["paycor_company"] == COMPANY]
    old = {r["employee_id"][3:]: r["employee_id"] for r in employees if r["end_reason"] == "Converted to branch ID"}
    new = {r["employee_id"][-4:]: r["employee_id"] for r in employees
           if r["employee_id"].startswith("HS") and r["start_period"] == PERIOD}
    return [(COMPANY, old[n], new[n], PERIOD) for n in sorted(old.keys() & new.keys())]


if __name__ == "__main__":
    with Path(__file__).with_name("kendrick_employee_crosswalk.csv").open("w", newline="") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(("paycor_company", "legacy_employee_id", "branch_employee_id", "effective_period"))
        writer.writerows(generate())
