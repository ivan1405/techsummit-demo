from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from pipeline.config import Settings
from pipeline.insurance import GRAINS
from pipeline import insurance_approval, insurance_rebuild
from pipeline.lake import Lake
from pipeline.run import run

SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources"


@pytest.fixture
def lake():
    with mock_aws():
        settings = Settings(sources_dir=str(SOURCES), llm_provider="none", openlineage_url="")
        yield Lake(settings, client=boto3.client("s3", region_name="us-east-1"))


def test_insurance_rebuild_reconciles_and_approval_preserves_other_facts():
    with mock_aws():
        lake = Lake(Settings(insurance_dir=str(SOURCES.parent / "insurance")),
                    client=boto3.client("s3", region_name="us-east-1"))
        summary = run(lake.settings, lake)
        assert set(summary["gold"]) == set(GRAINS)
        assert set(summary["silver"]) == set(insurance_rebuild.DELIVERIES)
        assert summary["contracts_failed"] == []
        revenue = lake.read_parquet("gold", "fact_revenue_monthly")
        assert len(revenue) == 415159
        assert revenue["_data_origin"].eq("reconstructed_from_deliveries").all()
        assert lake.read_parquet("gold", "dim_agency")["_data_origin"].eq("synthetic_snapshot").all()
        reports = {row["table"]: row for row in summary["reconciliation"]}
        assert reports["fact_revenue_monthly"]["absolute_delta_cents"] == 0
        assert reports["fact_revenue_monthly"]["unresolved_cents"] == 1025538458
        assert reports["fact_operating_expense_monthly"]["delta_cents"] == -1
        assert reports["fact_operating_expense_monthly"]["absolute_delta_cents"] == 9
        assert all(row["passed"] for row in reports.values())
        exceptions = lake.read_parquet("lineage", "insurance_mapping_exceptions")
        assert exceptions["mapping_status"].eq("unresolved").all()
        fees = exceptions.query("issue == 'Ambiguous fee classification'")
        assert len(fees) == 1935
        assert fees["candidate_mappings"].eq("CL-FEE, EB-FEE, PL-FEE").all()
        assert fees["source_record"].str.contains('"line_detail": null', regex=False).all()
        alias = exceptions.query("issue == 'Unmapped carrier alias' and source_code == 'Grt Lakes Mutual'")
        assert len(alias) == 208 and alias["source_record"].nunique() == 207
        assert alias["candidate_mappings"].eq("C002").all()
        premium = exceptions.query("issue == 'Missing written premium'")
        assert len(premium) == 323 and premium["source_record"].nunique() == 322
        assert premium["source_record"].str.contains('"written_prem": ""', regex=False).all()
        dictionary = lake.read_parquet("lineage", "data_dictionary")
        president = dictionary.query("dataset == 'gold.dim_agency' and column_name == 'agency_president'").iloc[0]
        assert president["pii"] == "name"
        assert president["pii_origin"] == "bronze.dim_agency_snapshot.agency_president"
        edges = lake.read_parquet("lineage", "lineage_columns")
        edge = edges.query("target_dataset == 'gold.fact_revenue_monthly' and target_column == 'revenue'").iloc[0]
        assert edge["source_dataset"] == "silver.epic_commissions"
        assert "Aggregate" in edge["transformation"]

        original = summary["mapping_versions"]["mapping_carrier"]
        approved = insurance_approval.proposal(lake, "approve", original)
        changed = run(lake.settings, lake, "mapping_approve", carrier_csv=approved)
        insurance_approval.activate(lake, approved)
        assert changed["scope"] == "carrier_mapping"
        new_version = changed["mapping_versions"]["mapping_carrier"]
        assert original != new_version
        assert lake.read_parquet("gold", "fact_operating_expense_monthly")["_run_id"].eq(summary["run_id"]).all()
        assert next(row for row in changed["coverage"] if row["source_system"] == "HawkSoft")["unresolved"] == 0
        rules = lake.read_parquet("lineage", "insurance_rule_usage")
        applied = rules.loc[rules["_run_id"].eq(changed["run_id"]) & rules.rule.str.contains("Grt Lakes Mutual")]
        assert applied["source_records"].tolist() == [207]
        assert applied["rule_id"].iloc[0].startswith(f"mapping_carrier@{new_version}#")
        checked = lake.read_parquet("lineage", "lineage_columns")
        assert checked.loc[checked.run_id.eq(changed["run_id"]), "transformation"].str.contains(new_version).any()
        with pytest.raises(insurance_approval.ApprovalError, match="mapping changed"):
            insurance_approval.proposal(lake, "reset", original)
        restored = insurance_approval.proposal(lake, "reset", new_version)
        assert restored == insurance_approval.base_csv(lake)
        reset = run(lake.settings, lake, "mapping_reset", carrier_csv=restored)
        insurance_approval.activate(lake, restored)
        assert reset["mapping_versions"]["mapping_carrier"] == original
        assert next(row for row in reset["coverage"] if row["source_system"] == "HawkSoft")["unresolved"] == 207
        rebuilt = lake.read_parquet("gold", "fact_revenue_monthly")
        run_columns = ["_run_id", "_processed_at"]
        assert rebuilt.drop(columns=run_columns).equals(revenue.drop(columns=run_columns))
        assert rebuilt.carrier_id.eq("UNRESOLVED_CARRIER").any()
        assert rebuilt.sub_line_code.eq("UNRESOLVED_LOB").any()


def test_full_pipeline_writes_all_layers_and_lineage(lake):
    summary = run(lake.settings, lake)

    assert set(summary["gold"]) == {"sales", "customer_360", "product_performance", "daily_revenue",
                                    "review_insights"}
    sales = lake.read_parquet("gold", "sales")
    assert len(sales) == summary["gold"]["sales"] > 0
    assert (sales["_run_id"] == summary["run_id"]).all()
    assert lake.read_parquet("silver", "orders")["_source_uri"].str.startswith("s3://bronze/orders/").all()

    jobs = lake.read_parquet("lineage", "lineage_jobs")
    assert len(jobs) == 11 and set(jobs["status"]) == {"COMPLETE"}
    cols = lake.read_parquet("lineage", "lineage_columns")
    revenue = cols[(cols.target_dataset == "gold.customer_360") & (cols.target_column == "revenue")]
    assert set(revenue["source_dataset"]) == {"gold.sales"}
    amount = cols[(cols.target_dataset == "silver.orders") & (cols.target_column == "amount")]
    assert set(amount["source_column"]) == {"quantity", "unit_price"}
    dq = lake.read_parquet("lineage", "data_quality")
    assert dq["rows_affected"].sum() > 0

    run(lake.settings, lake)
    assert len(lake.read_parquet("lineage", "lineage_runs")) == 2
    dd = lake.read_parquet("lineage", "data_dictionary")
    pii = dd[dd["run_id"] == dd["run_id"].iloc[-1]].set_index(["dataset", "column_name"])["pii"]
    assert pii["gold.customer_360", "email"] == "email" and pii["gold.sales", "customer_name"] == "name"
    assert pii["gold.customer_360", "revenue"] == ""
    outputs = lake.read_parquet("lineage", "lineage_outputs")
    assert outputs["run_id"].nunique() == 2
    latest = outputs[outputs["run_id"] == outputs["run_id"].iloc[-1]].set_index("dataset")
    assert latest.loc["gold.customer_360", "rows"] > 0 and latest.loc["silver.orders", "columns"] > 0


def test_pipeline_writes_data_dictionary_for_every_layer(lake):
    summary = run(lake.settings, lake)

    dd = lake.read_parquet("lineage", "data_dictionary")
    assert set(dd["run_id"]) == {summary["run_id"]}
    assert {"bronze.orders", "silver.reviews", "gold.customer_360"} <= set(dd["dataset"])
    revenue = dd[(dd.dataset == "gold.customer_360") & (dd.column_name == "revenue")].iloc[0]
    assert revenue["description"].startswith("Completed revenue")
    assert revenue["upstream"] == "gold.sales.amount, gold.sales.status"
    raw = dd[(dd.dataset == "bronze.orders") & (dd.column_name == "unit_price")].iloc[0]
    assert raw["upstream"] == "source.orders.csv.unit_price" and raw["sample_values"]
    business = dd[~dd.column_name.str.startswith("_")]
    assert (business["description"] != "").all(), business[business["description"] == ""][["dataset", "column_name"]]


def test_pipeline_checks_gold_contracts(lake):
    summary = run(lake.settings, lake)

    checks = lake.read_parquet("lineage", "contract_checks")
    assert set(checks["run_id"]) == {summary["run_id"]}
    assert {"gold.sales", "gold.customer_360", "gold.daily_revenue"} <= set(checks["dataset"])
    assert (checks["status"] == "pass").all(), checks[checks.status != "pass"]
    assert summary["contracts_failed"] == []
    assert {"row_count", "schema", "unique:order_id", "not_null:amount"} <= set(checks[checks.dataset == "gold.sales"]["check"])


def test_contract_violations_are_reported():
    import pandas as pd
    from pipeline import contracts

    df = pd.DataFrame({"order_id": ["O1", "O1"], "order_date": ["2026-01-01", None], "customer_id": ["C1", "C2"],
                       "amount": ["10", "x"], "quantity": [1, 2]})
    by_check = {r["check"]: r for r in contracts.evaluate("sales", df, "r1")}
    assert by_check["row_count"]["status"] == "fail"
    assert by_check["unique:order_id"]["status"] == "fail"
    assert by_check["not_null:order_date"]["status"] == "fail"
    assert by_check["type:amount"]["observed"] == "string" and by_check["type:amount"]["status"] == "fail"
    assert by_check["schema"]["status"] == "pass"
