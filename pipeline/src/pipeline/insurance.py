"""Insurance snapshot definitions and source audit."""

import csv
import io
import json

import pandas as pd

from . import insurance_rebuild as rebuild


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
AUDIT_SOURCES = ("ezlynx_commissions", "hawksoft_commissions", "ams360_commissions",
                 "mapping_line_of_business", "mapping_carrier")
SOURCES.update(rebuild.DELIVERIES)
SOURCES.update(rebuild.CODEBOOKS)
DESCRIPTION = "Import supplied synthetic insurance snapshot without reconstructing it from AMS or GL"
REBUILT_DESCRIPTION = "Aggregate normalized deliveries using versioned mapping CSVs"
REBUILT_TYPES = {rebuild.REVENUE: ("written_premium", "revenue", "policy_count"), rebuild.EXPENSE: ("amount",)}
FINANCIAL_COLUMNS = {
    rebuild.REVENUE: {"revenue": "Net source commission or fee in USD, including signed chargebacks.",
                      "written_premium": "Written premium in USD; unknown when any source premium in the group is blank.",
                      "policy_count": "Sum of delivered items after exact-row deduplication.",
                      "carrier_id": "Canonical carrier; null for carrierless fees, UNRESOLVED_CARRIER for an unmapped alias.",
                      "sub_line_code": "Mapped coverage code, or UNRESOLVED_LOB if the source classification is ambiguous."},
    rebuild.EXPENSE: {"amount": "USD GL debits less credits, including prior-period adjustments.",
                      "gl_account": "Chart-of-accounts prefix from the source account.",
                      "pl_line": "P&L classification from the chart-of-accounts codebook.",
                      "expense_class": "Operating or non-recurring classification from the account codebook."},
}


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
    types = {col: "number" for col in REBUILT_TYPES.get(table, ())}
    required = [col for col in (*GRAINS[table], *types) if col not in ("carrier_id", "written_premium")]
    return {
        "owner": "Brokerage Finance" if types else "Insurance demo snapshots",
        "key": GRAINS[table],
        "not_null": required,
        "types": types,
        "rows": (1, 1_000_000),
        "max_age_minutes": (35 if types else 7) * 24 * 60,
        "columns": [*GRAINS[table], *types, *FINANCIAL_COLUMNS.get(table, {}), "_data_origin"] if types else list(frame),
    }
