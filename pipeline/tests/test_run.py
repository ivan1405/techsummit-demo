from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from pipeline.config import Settings
from pipeline import expense
from pipeline.lake import Lake
from pipeline.run import run

SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources"


@pytest.fixture
def lake():
    with mock_aws():
        settings = Settings(sources_dir=str(SOURCES), llm_provider="none", openlineage_url="")
        yield Lake(settings, client=boto3.client("s3", region_name="us-east-1"))


def test_expense_pipeline_reconciles_and_versions_raw_inputs():
    with mock_aws():
        settings = Settings(expense_dir=str(SOURCES.parent / "expense"))
        lake = Lake(settings, client=boto3.client("s3", region_name="us-east-1"))
        baseline = run(settings, lake)
        assert baseline["contracts_failed"] == []
        assert {r["table"]: r["actual_rows"] for r in baseline["reconciliation"] if r["passed"]} == {
            expense.PNL: 352078, expense.EXC: 498, expense.RECON: 6883,
        }
        pnl = lake.read_parquet("gold", expense.PNL)
        assert pnl.mapping_version.str.len().eq(64).all()
        assert pnl.mapping_rule_id.str.startswith("VR-001").any()
        edges = lake.read_parquet("lineage", "lineage_columns")
        assert ((edges.target_column == "activity") & (edges.source_column == "balance")).any()
        assert edges.transformation.str.contains(baseline["mapping_versions"]["local_coa_mapping"], regex=False).any()
        payroll = lake.read_parquet("lineage", "data_dictionary").query(
            "dataset == 'silver.payroll_register' and column_name == 'employee_id'")
        assert payroll.pii.tolist() == ["employee_id"]
        restatement = lake.read_parquet("gold", "fact_pnl_restatement_2024").set_index("account")
        delta = (restatement.restated - restatement.as_reported).round(2)
        assert delta["5000"] == 4693312.92 and delta["6110"] == 136840.26
        assert round(delta.sum(), 2) == 0
        v = baseline["mapping_versions"]["local_coa_mapping"]
        changed = expense.change_mapping(lake, {"action": "approve", "local_account": "6455",
                                               "account": "6110", "expected_version": v})
        assert changed["scope"] == "local_mapping"
        assert lake.read_parquet("silver", "trial_balance_ytd")._run_id.eq(baseline["run_id"]).all()
        assert lake.read_parquet("gold", "dim_account")._run_id.eq(baseline["run_id"]).all()
        exceptions = lake.read_parquet("gold", expense.EXC)
        assert exceptions.local_account.eq("6455").sum() == 0
        assert lake.read_parquet("gold", expense.PNL).mapping_rule_id.eq("CM-APPROVED-6455-T1-QB").sum() == 60
        with pytest.raises(expense.ApprovalError, match="mapping changed"):
            expense.change_mapping(lake, {"action": "reset", "expected_version": v})
        reset = expense.change_mapping(lake, {"action": "reset",
            "expected_version": changed["mapping_versions"]["local_coa_mapping"]})
        assert all(row["passed"] for row in reset["reconciliation"])
        recon_before = lake.read_parquet("gold", expense.RECON)
        review = {"period": "2026-09", "branch_code": "BR183", "action": "resolve", "reason": "Timing difference documented."}
        with pytest.raises(expense.ApprovalError, match="resolution reason"):
            expense.review_break(lake, {**review, "reason": " "})
        expense.review_break(lake, review)
        expense.review_break(lake, {**review, "action": "reset"})
        audit = lake.read_parquet("lineage", "expense_reconciliation_reviews")
        assert audit.action.tolist() == ["resolve", "reset"]
        assert audit.reason.iloc[0] == review["reason"]
        assert lake.read_parquet("gold", expense.RECON).equals(recon_before)
        content = (SOURCES.parent / "expense/samples/br039_nov_2026_trial_balance.csv").read_text()
        with pytest.raises(expense.ApprovalError, match="November 2026"):
            expense.change_trial_balance(lake, {"action": "upload", "content": content.replace("2026-11", "2026-10")})
        expense.change_trial_balance(lake, {"action": "upload", "content": content})
        pnl = lake.read_parquet("gold", expense.PNL).query("branch_code == 'BR039' and period == '2026-11'")
        assert not pnl.source.str.startswith("Estimate").any()
        assert len(pnl.query("source == 'Trial balance'")) > 0
        missing = "branch_code == 'BR039' and issue == 'Trial balance not received'"
        assert lake.read_parquet("gold", expense.EXC).query(missing).empty
        reset_tb = expense.change_trial_balance(lake, {"action": "reset"})
        assert all(row["passed"] for row in reset_tb["reconciliation"])
        assert len(lake.read_parquet("gold", expense.EXC).query(missing)) == 1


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
