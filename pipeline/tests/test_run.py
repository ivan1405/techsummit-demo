import base64
import io
import zipfile
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from pipeline.config import Settings
from pipeline import abry
from pipeline.lake import Lake
from pipeline.run import run

SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources"


@pytest.fixture
def lake():
    with mock_aws():
        settings = Settings(sources_dir=str(SOURCES), llm_provider="none", openlineage_url="")
        yield Lake(settings, client=boto3.client("s3", region_name="us-east-1"))


def test_abry_pipeline_parity_and_live_workflows():
    root = SOURCES.parent / "abry"
    with mock_aws():
        settings = Settings(abry_dir=str(root))
        lake = Lake(settings, client=boto3.client("s3", region_name="us-east-1"))
        baseline = run(settings, lake)
        assert {r["table"] for r in baseline["reconciliation"] if r["passed"]} == {
            abry.FACT, abry.RECON, abry.WORKFLOW, abry.HEATMAP, abry.COMP, abry.BRIDGE}
        tb = lake.read_parquet("silver", abry.TB)
        assert set(tb.layout) == {"F1", "F2", "F3", "F4"}
        assert tb.filename.nunique() == 3360
        fact = lake.read_parquet("gold", abry.FACT)
        assert fact.mapping_version.str.len().eq(64).all()
        assert fact.rule_id.eq("VR-001").any()
        detail = lake.read_parquet("gold", "fact_close_detail_coverage")
        assert detail.detail_pct.round().tolist() == [59, 93]
        owned = lake.read_parquet("gold", "fact_owned_prior_year")
        assert owned[owned.prior_basis.eq("Pro forma")].eval("prior_period < acquisition_month").all()
        assert owned[owned.prior_basis.eq("Actual")].eval("prior_period >= acquisition_month").all()
        assert {"Actual", "Pro forma"}.issubset(owned.prior_basis)
        bridge = lake.read_parquet("gold", abry.BRIDGE)
        movers = bridge[bridge.bucket.str.startswith("Structure changes")]
        assert len(movers) == 2 and movers.change.eq(0).all() and movers.people.gt(0).all()
        flags = lake.read_parquet("gold", abry.HEATMAP)
        assert flags.classification.value_counts().to_dict() == {
            "Needs review": 41, "Reclassification": 27, "Real change": 13, "Timing": 12}
        review = {"agency_id": "AG206", "account": "6900", "action": "resolve", "reason": "Verified variance."}
        with pytest.raises(abry.ReviewError, match="reason"):
            abry.review_flag(lake, {**review, "reason": ""})
        abry.review_flag(lake, review)
        abry.review_flag(lake, {**review, "action": "reopen"})
        audit = lake.read_parquet("lineage", "abry_heatmap_reviews")
        assert audit.action.tolist() == ["resolve", "reopen"]
        assert audit.reason.iloc[0] == "Verified variance."
        assert lake.read_parquet("gold", abry.HEATMAP).equals(flags)
        assert abry.commentary_context(lake, review)["largest_lines"]
        decision = {**review, "action": "approve", "approver": "Demo Reviewer", "commentary": "Verified both amounts."}
        abry.change_commentary(lake, decision)
        abry.change_commentary(lake, {**decision, "action": "reset"})
        commentary = lake.read_parquet("lineage", "hs_variance_commentary")
        assert commentary.action.tolist() == ["approve", "reset"]
        assert commentary.commentary.tolist() == ["Verified both amounts.", ""]
        v = baseline["mapping_versions"][abry.PAY_RULES]
        assert abry.mapping_context(lake, "AG055", "RETRO")["dataset_suggestion"] == "5100"
        changed = abry.change_mapping(lake, {"action": "approve", "agency_id": "AG055",
            "local_account": "RETRO", "account": "5100", "expected_version": v, "approver": "Demo Reviewer"})
        assert changed["mapping_versions"][abry.PAY_RULES] != v
        approval = lake.read_parquet("lineage", "hs_mapping_approvals").iloc[0]
        assert (approval.approver, approval.approver_role) == ("Demo Reviewer", "Analyst")
        assert approval.approved_at and approval.mapping_version == changed["mapping_versions"][abry.PAY_RULES]
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(abry.history_package(lake)["archive"]))) as archive:
            assert {"mapping_change_log.csv", "history_mapping_exceptions.csv", "live_mapping_approvals.csv"}.issubset(archive.namelist())
            assert b"Demo Reviewer" in archive.read("live_mapping_approvals.csv")
            assert any(approval.mapping_version in name for name in archive.namelist())
        assert lake.read_parquet("silver", abry.TB)._run_id.eq(baseline["run_id"]).all()
        workflow = lake.read_parquet("gold", abry.WORKFLOW)
        assert workflow.status.eq("Proposed - needs review").sum() == 93
        reset = abry.change_mapping(lake, {"action": "reset", "expected_version": changed["mapping_versions"][abry.PAY_RULES]})
        assert reset["mapping_versions"][abry.PAY_RULES] == v
        assert lake.read_parquet("gold", abry.WORKFLOW).status.eq("Proposed - needs review").sum() == 94
        dept = lake.read_parquet("gold", "fact_department_review")
        first = dept.iloc[0]
        assert first.department_code == "SVC" and first.status == "Awaiting review"
        department_change = abry.change_department(lake, {
            "action": "approve", "expected_version": first.department_version, "agency_id": first.agency_id,
            "rule_id": first.department_rule, "approver": "Demo Reviewer",
        })
        revised = lake.read_parquet("gold", "fact_department_review")
        assert revised.status.eq("Approved").sum() == 1
        assert lake.read_parquet("gold", abry.FACT).department_rule.eq(f"{first.department_rule}-{first.agency_id}").any()
        abry.change_department(lake, {"action": "reset", "expected_version": department_change["mapping_versions"][abry.DEPT_RULES]})
        assert lake.read_parquet("gold", "fact_department_review").department_baseline.all()

        def kendrick_hires():
            return lake.read_parquet("gold", abry.BRIDGE_DETAIL).query(
                "agency_id == 'AG170' and bucket == 'Hires' and version == 'Available employee ID crosswalk'").change.sum()

        assert kendrick_hires() == pytest.approx(1583189.09)
        content = (root / "samples/kendrick_employee_crosswalk.csv").read_text()
        abry.change_crosswalk(lake, {"action": "upload", "content": content})
        assert kendrick_hires() == pytest.approx(182761.86)
        abry.change_crosswalk(lake, {"action": "reset"})
        assert kendrick_hires() == pytest.approx(1583189.09)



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
