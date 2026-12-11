"""The demo's supplied synthetic snapshots, not reconstructed accounting data."""

import csv
import io
import json

import pandas as pd


GRAINS = {
    "dim_agency": ["agency_id"],
    "dim_carrier": ["carrier_id"],
    "dim_date": ["period"],
    "dim_line_of_business": ["sub_line_code"],
    "dim_producer": ["producer_id"],
    "fact_budget_monthly": ["period", "agency_id"],
    "fact_carrier_loss_ratio_annual": ["year", "agency_id", "carrier_id"],
    "fact_client_retention_monthly": ["period", "agency_id", "line_of_business"],
    "fact_headcount_monthly": ["period", "agency_id"],
    "fact_operating_expense_monthly": ["period", "agency_id", "gl_account"],
    "fact_producer_monthly": ["period", "producer_id"],
    "fact_revenue_monthly": ["period", "agency_id", "sub_line_code", "carrier_id", "revenue_type"],
}
SOURCES = {f"{table}_snapshot": f"gold/{table}.csv" for table in GRAINS}
EXCEPTION_TABLE = "insurance_mapping_exceptions"
AUDIT_SOURCES = {
    "ezlynx_commissions": "raw/ams_ezlynx/ezlynx_commissions.jsonl",
    "hawksoft_commissions": "raw/ams_hawksoft/hawksoft_commissions.csv",
    "ams360_commissions": "raw/ams_ams360/ams360_commission_statement.csv",
    "mapping_line_of_business": "mapping/mapping_line_of_business.csv",
    "mapping_carrier": "mapping/mapping_carrier.csv",
}
SOURCES.update(AUDIT_SOURCES)
DESCRIPTION = "Import supplied synthetic insurance snapshot without reconstructing it from AMS or GL"


def mapping_exceptions(read) -> pd.DataFrame:
    def csv_rows(source):
        return csv.DictReader(io.StringIO(read(source).decode("utf-8")))

    issues = []

    def record(source, row_number, row, issue, code, candidates, next_step):
        issues.append({
            "source_dataset": f"bronze.{source}", "source_record_number": row_number,
            "issue": issue, "mapping_status": "unresolved", "source_code": code,
            "candidate_mappings": candidates, "integration_suggestion": next_step,
            "source_record": json.dumps(row, ensure_ascii=False),
        })

    fee_codes = sorted({r["sub_line_code"] for r in csv_rows("mapping_line_of_business")
                        if r["source_system"] == "EZLynx" and r["source_line_code"] == "agency_fee"})
    for number, line in enumerate(read("ezlynx_commissions").splitlines(), 1):
        row = json.loads(line)
        if row["line"] == "agency_fee" and not row["line_detail"]:
            record("ezlynx_commissions", number, row, "Ambiguous fee classification", row["line"],
                   ", ".join(fee_codes), "Supply line_detail or a stable transaction ID and fee classification feed.")

    aliases = {r["source_carrier"]: r["carrier_id"] for r in csv_rows("mapping_carrier")
               if r["source_system"] == "HawkSoft"}
    for number, row in enumerate(csv_rows("hawksoft_commissions"), 1):
        if row["Carrier"] and row["Carrier"] not in aliases:
            candidate = aliases.get("Great Lakes", "") if row["Carrier"] == "Grt Lakes Mutual" else ""
            record("hawksoft_commissions", number, row, "Unmapped carrier alias", row["Carrier"],
                   candidate, "Verify the alias and approve a source-specific carrier mapping before applying it.")

    for number, row in enumerate(csv_rows("ams360_commissions"), 1):
        if not row["written_prem"].strip():
            record("ams360_commissions", number, row, "Missing written premium", "",
                   "", "Keep commission; request a corrected statement or crosswalk on a stable transaction ID.")
    return pd.DataFrame(issues, columns=[
        "source_dataset", "source_record_number", "issue", "mapping_status", "source_code",
        "candidate_mappings", "integration_suggestion", "source_record",
    ]).astype({"source_dataset": "string", "source_record_number": "int64", "issue": "string",
               "mapping_status": "string", "source_code": "string", "candidate_mappings": "string",
               "integration_suggestion": "string", "source_record": "string"})


def read_snapshot(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), dtype={"gl_account": "string"})
    df["_data_origin"] = "synthetic_snapshot"
    return df


def contract(table: str, frame: pd.DataFrame) -> dict:
    return {
        "owner": "Insurance demo snapshots",
        "key": GRAINS[table],
        "not_null": [key for key in GRAINS[table]
                     if not (table == "fact_revenue_monthly" and key == "carrier_id")],
        "rows": (1, 1_000_000),
        "max_age_minutes": 7 * 24 * 60,
        "columns": list(frame.columns),
    }
