"""Build the Abry expense model from source deliveries and governed reference mappings."""

import base64
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from botocore.exceptions import ClientError

from . import contracts, dictionary, ops
from .highstreet import detail_coverage, owned_comparison, route_departments, structure_changes
from .lineage import LineageRecorder

NOV = "2026-11"
TB = "trial_balances"
FACT = "fact_expense_mapped_monthly"
RECON = "fact_reconciliation_monthly"
WORKFLOW = "fact_mapping_workflow_2026_11"
HEATMAP = "fact_opex_heatmap_flags_2026_11"
COMP = "fact_comp_workbook_2026_11"
BRIDGE = "fact_comp_bridge_q3_2026_summary"
BRIDGE_DETAIL = "fact_comp_bridge_q3_2026_by_employee"
BRIDGE_REFERENCE = "fact_comp_bridge_q3_2026_reference"
RESTATEMENT = "fact_paycor_restatement"
RAW = {
    "netsuite_gl": "raw/netsuite/gl_transaction_lines.csv",
    "planning_budget": "raw/netsuite/planning_budget.csv",
    "tipalti_bills": "raw/tipalti/bill_lines.csv",
    "concur_expenses": "raw/concur/expense_lines.csv",
    "paycor_earnings": "raw/paycor/earnings_detail.csv",
    "paycor_employees": "raw/paycor/employees.csv",
}
GOVERNED = {
    **{n: f"mapping/reference/{n}.csv" for n in (
        "entity_master", "branches", "branch_region_hierarchy", "department_codes", "employee_id_crosswalk",
        "chart_of_accounts", "standard_expense_taxonomy", "earnings_taxonomy", "department_routing",
        "department_approvals")},
    **{n: f"mapping/current/{n}.csv" for n in ("entity_coa_mapping", "paycor_earnings_code_mapping")},
    **{n: f"gold/mapping_approved/{n}.csv" for n in (
        "entity_coa_mapping_approved", "paycor_earnings_code_mapping_approved", "vendor_rules_approved")},
}
COMP_TYPES = {"Salary", "Draw", "Commission", "Bonus", "Overtime", "Employer taxes", "Health benefits", "Retirement"}
PAY_RULES = "paycor_earnings_code_mapping_approved"
CROSSWALK = "employee_id_crosswalk"
DEPT_RULES = "department_approvals"
ACTIVE = {PAY_RULES: "abry/active_paycor.csv", CROSSWALK: "abry/active_crosswalk.csv",
          DEPT_RULES: "hs/active_departments.csv"}
REVENUE_LOCAL = {"4000", "40100", "200"}
CODE_COLUMNS = {c: str for c in ("local_account", "gl_account", "from_gl", "to_gl", "item", "office")}


def read_csv(data):
    return pd.read_csv(io.BytesIO(data), dtype=CODE_COLUMNS, keep_default_na=False)


def parse_trial_balance(text):
    first = text.splitlines()[0]
    if first == "Account,Description,Debit,Credit":
        frame = pd.read_csv(io.StringIO(text), dtype={"Account": str})
        return "F1", frame.Account, frame.Debit - frame.Credit, True
    if first == "GL Code,GL Description,Period Activity,YTD Balance":
        frame = pd.read_csv(io.StringIO(text), dtype={"GL Code": str})
        return "F3", frame["GL Code"], frame["Period Activity"], False
    if first == "Account;Type;Amount":
        frame = pd.read_csv(io.StringIO(text), sep=";")
        account = frame.Account.str.extract(r"\[([^\]]+)\]$", expand=False)
        if account.isna().any():
            raise ValueError("Missing bracketed trial-balance account code.")
        amount = frame.Amount.str.replace(r"[$,)]", "", regex=True).str.replace("(", "-", regex=False)
        return "F4", account, amount.astype(float), False
    if text.splitlines()[3:4] == ["Acct #,Account Name,Balance"]:
        frame = pd.read_csv(io.StringIO(text), skiprows=3, dtype={"Acct #": str})
        return "F2", frame["Acct #"], frame.Balance, True
    raise ValueError("Unrecognized trial-balance layout.")


def land_trial_balances(root, entities, store):
    by_submitter = entities.set_index("tb_submitter").agency_id
    rows = []
    for path in sorted(root.glob("*/*.csv")):
        period = path.parent.name
        submitter, stamp = path.stem.rsplit("_", 1)
        if stamp != period.replace("-", "") or not re.fullmatch(r"\d{4}-\d{2}", period):
            raise ValueError(f"Trial-balance period does not match its filename: {path.name}")
        raw = path.read_bytes()
        store(f"{TB}/{period}/{path.name}", raw)
        layout, accounts, amounts, ytd = parse_trial_balance(raw.decode("utf-8-sig"))
        rows.extend((period, by_submitter[submitter], path.name, layout, account, amount, ytd)
                    for account, amount in zip(accounts, amounts))
    return pd.DataFrame(rows, columns=["period", "agency_id", "filename", "layout", "local_account", "source_amount", "is_ytd"])


def normalize_trial_balances(frame):
    frame = frame.sort_values(["agency_id", "period"], kind="stable").reset_index(drop=True)
    rows = []
    ytd = {}
    for (agency, period), month in frame.groupby(["agency_id", "period"], sort=True):
        key = (agency, period[:4])
        prior = ytd.setdefault(key, {})
        for entry in month.itertuples():
            previous = prior.get(entry.local_account, 0)
            activity = entry.source_amount - previous if entry.is_ytd else entry.source_amount
            prior[entry.local_account] = previous + activity
            rows.append(round(activity, 2))
    return frame.assign(activity=rows)


def effective_regions(hierarchy):
    rows = {}
    for r in hierarchy.itertuples():
        for period in pd.period_range(max(r.effective_from, "2024-01"), min(r.effective_to or NOV, NOV), freq="M"):
            key = (r.agency_id, str(period))
            if key in rows and rows[key] != r.region:
                raise ValueError(f"Conflicting effective regions for {key}.")
            rows[key] = r.region
    return rows


def normalize(frames):
    entities = frames["entity_master"]
    sub = entities.set_index("netsuite_subsidiary").agency_id
    company = entities.set_index("paycor_company").agency_id
    silver = {}
    for name in RAW:
        frame = frames[name]
        if "subsidiary" in frame:
            frame = frame.assign(agency_id=frame.subsidiary.map(sub))
        if "paycor_company" in frame:
            frame = frame.assign(agency_id=frame.paycor_company.map(company))
        if frame.agency_id.isna().any():
            raise ValueError(f"{name} contains an unknown legal entity.")
        silver[name] = frame
    silver[TB] = normalize_trial_balances(frames[TB])
    return silver


def mapped_expenses(silver, maps, versions):
    chart = maps["chart_of_accounts"].set_index("gl_account")
    by_category = chart.reset_index().set_index("standard_category").gl_account
    vendor = maps["vendor_rules_approved"]
    direct = vendor[vendor.condition.str.fullmatch("vendor = [^=]+")].assign(
        vendor=lambda x: x.condition.str.removeprefix("vendor = ")).set_index("vendor")
    tip = silver["tipalti_bills"].rename(columns={"location": "branch_id"}).copy()
    tip["from_gl"] = tip.gl_account
    tip["standard_category"] = tip.vendor.map(direct.standard_category).fillna(tip.gl_account.map(chart.standard_category))
    tip["rule_id"] = tip.vendor.map(direct.rule_id).fillna("VR-006")
    amazon = tip.vendor.eq("Amazon Business")
    hardware = tip.line_description.isin(["Monitors", "Docking stations", "Keyboards"])
    tip.loc[amazon & hardware, ["standard_category", "rule_id"]] = ["IT hardware & support", "VR-003"]
    tip.loc[amazon & ~hardware, ["standard_category", "rule_id"]] = ["Supplies & postage", "VR-004"]
    tip["gl_account"] = tip.standard_category.map(by_category)
    tip["department"] = ""
    con = silver["concur_expenses"].assign(branch_id="", department="", rule_id="CNQ-T&E")
    con.loc[con.expense_type.eq("Software subscription"), ["gl_account", "rule_id"]] = ["6100", "VR-005"]
    bank = silver["netsuite_gl"].query("source == 'MANUAL_JE'").rename(
        columns={"posting_period": "period", "location": "branch_id"}).assign(rule_id="GL-6800")
    pay = silver["paycor_earnings"].merge(
        maps["paycor_earnings_code_mapping_approved"][["paycor_company", "earnings_code", "rule_id", "gl_account", "status"]],
        on=["paycor_company", "earnings_code"], how="left", validate="many_to_one")
    if pay.rule_id.isna().any():
        raise ValueError("A Paycor earnings code has no reference rule.")
    pending = pay.status.eq("Pending review")
    pay.loc[pending, ["gl_account", "rule_id"]] = ["5100", "PAY-AS-REPORTED"]
    pay = pay.assign(branch_id="", department=pay.department_code)
    pay = route_departments(pay, maps["department_routing"], maps["department_codes"], maps[DEPT_RULES])
    pay.loc[pay.department_rule.ne(""), "department_mapping_version"] = versions["department_routing"]
    pay.loc[pay.department_rule.str.match(r"DEP-\d+-AG"), "department_mapping_version"] = versions[DEPT_RULES]
    tb = silver[TB].loc[lambda x: ~x.local_account.isin(REVENUE_LOCAL)].merge(
        maps["entity_master"][["agency_id", "local_chart"]], on="agency_id", validate="many_to_one")
    tb = tb.merge(maps["entity_coa_mapping_approved"], on=["local_chart", "local_account"], how="left")
    if tb.rule_id.isna().any():
        raise ValueError("A trial-balance account has no governed allocation.")
    tb = tb.loc[~tb.standard_category.isin(COMP_TYPES)].assign(
        amount=lambda x: x.activity * x.split_share, department="", branch_id="")
    pf = silver["netsuite_gl"].query("source == 'PRO_FORMA'").rename(
        columns={"posting_period": "period", "location": "branch_id"}).assign(rule_id="PF")

    keys = ["period", "agency_id", "branch_id", "department", "gl_account", "rule_id"]
    grains = [
        (tip, "Tipalti", "Transaction detail", "vendor_rules_approved"),
        (con, "Concur", "Transaction detail", "vendor_rules_approved"),
        (bank, "NetSuite journal", "Transaction detail", "chart_of_accounts"),
        (pay, "Paycor", "Transaction detail", "paycor_earnings_code_mapping_approved"),
        (tb, "Trial balance", "Account total only", "entity_coa_mapping_approved"),
        (pf, "Pro forma (NetSuite)", "Account total only", "chart_of_accounts"),
    ]
    fact = pd.concat([
        frame.groupby(keys + (["department_rule", "department_mapping_version"] if source == "Paycor" else []),
                      as_index=False, dropna=False).amount.sum().assign(
            source=source, basis="Pro forma" if source.startswith("Pro forma") else "Actual",
            detail_level=level, mapping_version=versions[version])
        for frame, source, level, version in grains
    ], ignore_index=True)
    fact = fact.join(chart[["expense_group", "standard_category"]], on="gl_account", validate="many_to_one")
    if fact.standard_category.isna().any():
        raise ValueError("A mapped GL account is not in the standard chart.")
    hierarchy = maps["branch_region_hierarchy"]
    regions = effective_regions(hierarchy)
    first_region = hierarchy.sort_values("effective_from").drop_duplicates("agency_id").set_index("agency_id").region
    fact["region"] = [regions.get((a, p), first_region[a]) for a, p in zip(fact.agency_id, fact.period)]
    fact["amount"] = fact.amount.round(2)
    return fact, pay, tip


def reconciliation(gl, fact):
    ledger = gl.groupby(["posting_period", "agency_id"]).amount.sum().rename_axis(["period", "agency_id"])
    mapped = fact.groupby(["period", "agency_id"]).amount.sum()
    report = pd.DataFrame({"netsuite_as_reported": ledger, "mapped": mapped}).fillna(0).reset_index()
    report["difference"] = (report.mapped - report.netsuite_as_reported).round(2)
    report["difference_pct"] = (report.difference / report.netsuite_as_reported.replace(0, float("nan"))).round(4)
    report["status"] = report.difference_pct.abs().gt(.02).map({True: "Investigate", False: "Reconciled"})
    return report.assign(note=report.status.eq("Investigate").map(
        {True: "Trial-balance payroll accrual differs from Paycor", False: ""}))


def compensation_workbook(fact, pay, budget, maps):
    agencies = maps["entity_master"][["agency_id", "agency_name"]].set_index("agency_id")
    regions = effective_regions(maps["branch_region_hierarchy"])
    actual = fact.loc[fact.basis.eq("Actual") & fact.standard_category.isin(COMP_TYPES)]
    approved = maps["chart_of_accounts"].query("standard_category in @COMP_TYPES").gl_account
    budget = budget.loc[budget.gl_account.isin(approved)]
    for kind, frame, value in (("actual", actual, "amount"), ("budget", budget, "budget_amount")):
        for scope, period in (("mtd", frame.period.eq(NOV)), ("ytd", frame.period.between("2026-01", NOV))):
            agencies[f"comp_{scope}_{kind}"] = frame.loc[period].groupby("agency_id")[value].sum().round(2)
    agencies["headcount_nov"] = pay.loc[pay.period.eq(NOV)].groupby("agency_id").employee_id.nunique()
    agencies = agencies.fillna(0)
    agencies = agencies.loc[agencies.comp_mtd_actual.ne(0) | agencies.comp_mtd_budget.ne(0)].copy()
    agencies["region"] = [regions[(a, NOV)] for a in agencies.index]
    for scope in ("mtd", "ytd"):
        agencies[f"{scope}_variance_pct"] = (agencies[f"comp_{scope}_actual"]
                                             / agencies[f"comp_{scope}_budget"].replace(0, float("nan")) - 1).round(4)
    agencies["flag"] = (agencies.ytd_variance_pct.abs().ge(.06) | agencies.mtd_variance_pct.abs().ge(.12)).map(
        {True: "Flag", False: ""})
    return agencies.reset_index()


def restatement(pay, maps):
    current = maps["paycor_earnings_code_mapping"][["paycor_company", "earnings_code", "gl_account"]]
    result = pay.merge(current.rename(columns={"gl_account": "from_gl"}),
                       on=["paycor_company", "earnings_code"], validate="many_to_one")
    result = result.loc[result.from_gl.ne(result.gl_account) & result.status.ne("Pending review")]
    return result.groupby(["period", "agency_id", "paycor_company", "earnings_code", "from_gl", "gl_account",
                           "rule_id"], as_index=False).amount.sum().round(2).rename(columns={"gl_account": "to_gl"})


def heatmap_flags(gl, budget, maps, reference):
    chart = maps["chart_of_accounts"].query("expense_group == 'Other OpEx'")
    actual = gl.loc[gl.posting_period.eq(NOV) & gl.source.ne("PRO_FORMA") & gl.gl_account.isin(chart.gl_account)]
    planned = budget.loc[budget.period.eq(NOV) & budget.gl_account.isin(chart.gl_account)]
    key = ["agency_id", "gl_account"]
    flag = pd.DataFrame({"actual": actual.groupby(key).amount.sum(), "budget": planned.groupby(key).budget_amount.sum()}).fillna(0)
    flag["variance"] = flag.actual - flag.budget
    flag["variance_pct"] = flag.variance / flag.budget.replace(0, float("nan"))
    flag = flag.loc[flag.variance.abs().ge(3000) & flag.variance_pct.abs().ge(.30)].reset_index()
    evidence = ["agency_name", "region", "gl_name", "classification", "detail_available", "draft_commentary"]
    flag = flag.merge(reference[key + evidence], on=key, how="left", validate="one_to_one")
    flag["classification"] = flag.classification.fillna("Needs review")
    flag["classification_origin"] = flag.draft_commentary.notna().map(
        {True: "supplied_synthetic_evidence", False: "unclassified"})
    return flag.round(2).sort_values("variance", key=abs, ascending=False)


def workflow(pay, tip, tb, reference):
    pay_nov = pay.loc[pay.period.eq(NOV)]
    pay_nov = pay_nov.assign(item=pay_nov.earnings_code + " " + pay_nov.earnings_description)
    by_pay = pay_nov.groupby(["agency_id", "item"], as_index=False).amount.sum()
    by_vendor = tip.loc[tip.period.eq(NOV)].groupby(["agency_id", "vendor"], as_index=False).amount.sum()
    by_tb = tb.loc[tb.period.eq(NOV) & ~tb.local_account.isin(REVENUE_LOCAL)]
    svc = pay_nov.loc[pay_nov.department_code.eq("SVC")].copy()
    svc["item"] = svc.employee_id + " (" + svc.job_title + ") posts to retired code SVC"
    by_svc = svc.groupby(["agency_id", "item"], as_index=False).amount.sum()
    items = pd.concat([
        by_pay.assign(item_type="Paycor earnings code"),
        by_vendor.rename(columns={"vendor": "item"}).assign(item_type="Tipalti vendor"),
        by_tb.rename(columns={"local_account": "item", "activity": "amount"}).assign(item_type="Trial-balance account"),
        by_svc.assign(item_type="Department code"),
    ])[["item_type", "agency_id", "item", "amount"]]
    keys = ["item_type", "agency_id", "item"]
    result = items.merge(reference.drop(columns="amount"), on=keys, how="left", validate="one_to_one")
    result["status"] = result.status.fillna("Proposed - needs review")
    result["evidence_origin"] = result.evidence.notna().map({True: "supplied_synthetic_evidence", False: "unclassified"})
    result["amount"] = result.amount.round(2)
    return result


def comp_bridge(pay, employees, maps):
    quarter = pay.loc[pay.period.between("2025-07", "2025-09") | pay.period.between("2026-07", "2026-09")].copy()
    quarter["year"] = quarter.period.str[:4]
    quarter = quarter.join(maps["chart_of_accounts"].set_index("gl_account").standard_category, on="gl_account")
    ids = maps["employee_id_crosswalk"].set_index(["paycor_company", "legacy_employee_id"]).branch_employee_id
    quarter["linked_employee_id"] = quarter.set_index(["paycor_company", "employee_id"]).index.map(ids)
    roster = employees.set_index(["paycor_company", "employee_id"]).end_reason
    acquisition = maps["entity_master"].set_index("agency_id").acquisition_month
    buckets = {"Salary": "Merit and salary", "Overtime": "Merit and salary",
               "Commission": "Commissions and draws", "Draw": "Commissions and draws",
               "Health benefits": "Benefits and taxes", "Retirement": "Benefits and taxes",
               "Employer taxes": "Benefits and taxes", "Bonus": "Bonus"}
    summaries = []
    for version, keys in (("Available employee ID crosswalk", quarter.linked_employee_id.fillna(quarter.employee_id)),
                          ("Without crosswalk (raw Paycor IDs)", quarter.employee_id)):
        keyed = quarter.assign(employee_key=keys)
        key = ["agency_id", "paycor_company", "employee_key"]
        comp = keyed.groupby([*key, "standard_category", "year"]).amount.sum().unstack("year", fill_value=0)
        overall = comp.groupby(level=key).sum()
        started = overall["2025"].eq(0) & overall["2026"].gt(0)
        ended = overall["2026"].eq(0) & overall["2025"].gt(0)
        starts = overall.loc[started].reset_index()
        starts["bucket"] = starts.agency_id.map(acquisition).gt("2025-07").map({True: "Acquisitions", False: "Hires"})
        ends = overall.loc[ended].reset_index()
        reasons = ends.set_index(["paycor_company", "employee_key"]).index.map(roster)
        ends["bucket"] = ["Cost initiatives" if x == "Position eliminated" else "Terminations" for x in reasons]
        continuing = comp.loc[~comp.index.droplevel("standard_category").isin(overall.loc[started | ended].index)].reset_index()
        continuing["bucket"] = continuing.standard_category.map(buckets)
        continuing = continuing.groupby([*key, "bucket"], as_index=False)[["2025", "2026"]].sum()
        detail = pd.concat([starts, ends, continuing], ignore_index=True).rename(
            columns={"2025": "q3_2025", "2026": "q3_2026"})
        detail["change"] = (detail.q3_2026 - detail.q3_2025).round(2)
        moves = structure_changes(keyed, key, overall.loc[~(started | ended)].index).assign(change=0.0)
        detail = pd.concat([detail.loc[detail.change.ne(0)], moves], ignore_index=True).assign(version=version)
        summaries.append(detail)
    detail = pd.concat(summaries, ignore_index=True)
    summary = detail.groupby(["version", "bucket"], as_index=False).agg(change=("change", "sum"),
                                                                        people=("employee_key", "size")).round(2)
    return summary, detail


def compare_reference(name, actual, reference):
    if name == BRIDGE:
        raw = "Without crosswalk (raw Paycor IDs)"
        a, b = (d.loc[d.version.eq(raw)].set_index("bucket").change for d in (actual, reference))
        difference = a.sub(b, fill_value=0).round(2).abs().max()
        grain, passed = "unlinked Q3 bridge bucket dollars", bool(difference <= .01)
    elif name == FACT:
        key = ["period", "agency_id", "source", "gl_account"]
        a, b = (d.groupby(key).amount.sum().round(2) for d in (actual, reference))
        difference = a.sub(b, fill_value=0).round(2).abs().max()
        grain, passed = "agency-month-source-account", bool(difference <= 2)
    elif name == RECON:
        key = ["period", "agency_id"]
        a, b = (d.set_index(key).sort_index() for d in (actual, reference))
        difference = a.mapped.sub(b.mapped).abs().max()
        grain = "agency-month"
        passed = a.netsuite_as_reported.round(2).equals(b.netsuite_as_reported.round(2)) and a.status.equals(b.status) and difference <= 3
    else:
        column = "flag" if name == COMP else "classification" if name == HEATMAP else "status"
        a, b = (d[column].value_counts().to_dict() for d in (actual, reference))
        difference = 0
        grain, passed = "status counts", len(actual) == len(reference) and a == b
    return {"table": name, "actual_rows": len(actual), "expected_rows": len(reference),
            "comparison_grain": grain, "max_difference_usd": float(round(difference, 2)), "passed": bool(passed)}


class ReviewError(ValueError):
    pass


def approver(body):
    name = str(body.get("approver") or "").strip()
    if not name or len(name) > 80 or name[0] in "=+-@" or any(c in name for c in "\r\n\t"):
        raise ReviewError("Enter a demo approver name (up to 80 characters).")
    return name


def mapping_audit(lake, result, action, kind, rule, agency, item, target, name, timestamp):
    version = result["mapping_versions"][kind]
    append_audit(lake, "hs_mapping_approvals", [{
        "action": action, "mapping": kind, "agency_id": agency, "item": item, "target": target,
        "rule_id": rule, "approver": name, "approver_role": "Analyst", "approved_at": timestamp,
        "mapping_version": version, "run_id": result["run_id"],
    }], result["run_id"])


def active_reference(lake, name):
    try:
        return lake.get_bytes(lake.settings.registry_bucket, ACTIVE[name])
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise
        return baseline_reference(lake, name)


def baseline_reference(lake, name):
    return (Path(lake.settings.abry_dir) / GOVERNED[name]).read_bytes()


def mapping_context(lake, agency, code):
    active = active_reference(lake, PAY_RULES)
    rules = read_csv(active)
    match = rules.loc[rules.agency_id.eq(agency) & rules.earnings_code.eq(code) & rules.status.eq("Pending review")]
    if len(match) != 1:
        raise ReviewError("Select an open Paycor earnings-code review.")
    row = match.iloc[0]
    chart = read_csv((Path(lake.settings.abry_dir) / GOVERNED["chart_of_accounts"]).read_bytes())
    similar = rules.loc[rules.paycor_company.eq(row.paycor_company) & rules.status.eq("Approved")]
    return {"agency_id": agency, "local_account": code, "local_account_name": row.earnings_description,
            "dataset_suggestion": row.gl_account,
            "chart": chart.loc[chart.standard_category.isin(COMP_TYPES), ["gl_account", "gl_name"]].rename(
                columns={"gl_account": "account", "gl_name": "account_name"}).to_dict("records"),
            "similar": similar[["earnings_code", "earnings_description", "earnings_type", "gl_account"]].to_dict("records")}


def change_mapping(lake, body):
    original = active_reference(lake, PAY_RULES)
    if hashlib.sha256(original).hexdigest() != body.get("expected_version"):
        raise ReviewError("The mapping version changed. Refresh and review the latest version.")
    action = body.get("action")
    timestamp = datetime.now(timezone.utc).isoformat()
    name = approver(body) if action == "approve" else ""
    rule = agency = code = target = ""
    if action == "reset":
        revised = baseline_reference(lake, PAY_RULES)
    elif action == "approve":
        agency, code, target = body.get("agency_id"), body.get("local_account"), body.get("account")
        context = mapping_context(lake, agency, code)
        if target not in {a["account"] for a in context["chart"]}:
            raise ReviewError("Choose a standard compensation account.")
        rules = read_csv(original)
        chart = read_csv((Path(lake.settings.abry_dir) / GOVERNED["chart_of_accounts"]).read_bytes())
        selected = rules.agency_id.eq(agency) & rules.earnings_code.eq(code)
        old_id = rules.loc[selected, "rule_id"].iloc[0]
        rule = f"{old_id}-ANALYST"
        rules["approver_role"] = rules.get("approver_role", "")
        rules["approved_at"] = rules.get("approved_at", "")
        rules.loc[selected, ["rule_id", "earnings_type", "gl_account", "method", "status", "approver", "approved_date"]] = [
            rule, chart.set_index("gl_account").loc[target, "standard_category"], target,
            "Analyst approved from November review", "Approved", name, timestamp[:10]]
        rules.loc[selected, ["approver_role", "approved_at"]] = ["Analyst", timestamp]
        revised = rules.to_csv(index=False).encode()
    else:
        raise ReviewError("Unknown mapping action.")
    if revised == original:
        raise ReviewError("The baseline is already active.")
    result = run_abry(lake, f"paycor_mapping_{action}", overrides={PAY_RULES: revised})
    lake.put_bytes(lake.settings.registry_bucket, ACTIVE[PAY_RULES], revised)
    mapping_audit(lake, result, action, PAY_RULES, rule, agency, code, target, name, timestamp)
    return result


def department_review(pay):
    pending = pay.loc[pay.period.eq(NOV) & pay.department_rule.ne("")].copy()
    pending["status"] = pending.department_rule.str.match(r"DEP-\d+-AG").map(
        {True: "Approved", False: "Awaiting review"})
    return (pending.groupby(["agency_id", "department_code", "department", "department_rule", "status"], as_index=False)
            .agg(postings=("employee_id", "size"), people=("employee_id", "nunique"), amount=("amount", "sum"))
            .round(2))


def change_department(lake, body):
    original = active_reference(lake, DEPT_RULES)
    if hashlib.sha256(original).hexdigest() != body.get("expected_version"):
        raise ReviewError("The department rule version changed. Refresh before approving.")
    action = body.get("action")
    timestamp = datetime.now(timezone.utc).isoformat()
    agency = rule = target = name = ""
    if action == "reset":
        revised = baseline_reference(lake, DEPT_RULES)
    elif action == "approve":
        name = approver(body)
        agency, rule = body.get("agency_id"), body.get("rule_id")
        rows = lake.read_parquet(lake.settings.gold_bucket, "fact_department_review")
        selected = rows.loc[rows.agency_id.eq(agency) & rows.department_rule.eq(rule) & rows.status.eq("Awaiting review")]
        if len(selected) != 1:
            raise ReviewError("Select an open department proposal.")
        target = selected.department.iloc[0]
        rules = pd.concat([read_csv(original), pd.DataFrame([{
            "agency_id": agency, "rule_id": rule, "effective_period": NOV,
            "approver": name, "approved_at": timestamp,
        }])], ignore_index=True)
        revised = rules.to_csv(index=False, lineterminator="\n").encode()
    else:
        raise ReviewError("Unknown department action.")
    if revised == original:
        raise ReviewError("The baseline is already active.")
    result = run_abry(lake, f"department_mapping_{action}", overrides={DEPT_RULES: revised})
    lake.put_bytes(lake.settings.registry_bucket, ACTIVE[DEPT_RULES], revised)
    mapping_audit(lake, result, action, DEPT_RULES, f"{rule}-{agency}" if rule else "",
                  agency, rule, target, name, timestamp)
    return result


def history_package(lake):
    manifest = json.loads(lake.get_bytes(lake.settings.gold_bucket, "_manifest.json"))
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
        pages = lake.s3.get_paginator("list_objects_v2")
        for name in manifest["mapping_versions"]:
            for page in pages.paginate(Bucket=lake.settings.bronze_bucket, Prefix=f"{name}/versions/"):
                for item in page.get("Contents", []):
                    key = item["Key"]
                    output.writestr(f"mappings/{name}@{Path(key).name}", lake.get_bytes(lake.settings.bronze_bucket, key))
        for name in ("mapping_change_log", "history_mapping_exceptions"):
            frame = lake.read_parquet(lake.settings.gold_bucket, name)
            output.writestr(f"{name}.csv", frame.loc[:, ~frame.columns.str.startswith("_")].to_csv(index=False))
        audit = read_audit(lake, "hs_mapping_approvals")
        output.writestr("live_mapping_approvals.csv", audit.to_csv(index=False))
        output.writestr("manifest.json", json.dumps({"run_id": manifest["run_id"],
                        "mapping_versions": manifest["mapping_versions"]}, indent=2))
    return {"archive": base64.b64encode(archive.getvalue()).decode("ascii")}


def read_audit(lake, table):
    try:
        return lake.read_parquet(lake.settings.lineage_bucket, table)
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise
        return pd.DataFrame()


def commentary_context(lake, body):
    agency, account = body.get("agency_id"), body.get("account")
    flags = lake.read_parquet(lake.settings.gold_bucket, HEATMAP)
    chosen = flags.loc[flags.agency_id.eq(agency) & flags.gl_account.eq(account)]
    if len(chosen) != 1:
        raise ReviewError("Select a November heat-map flag.")
    fields = ["agency_id", "gl_account", "gl_name", "actual", "budget", "variance", "classification"]
    result = chosen[fields].iloc[0].to_dict()
    ledger = lake.read_parquet(lake.settings.silver_bucket, "netsuite_gl")
    ledger = ledger.loc[ledger.agency_id.eq(agency) & ledger.gl_account.eq(account) &
                        ledger.posting_period.eq(NOV) & ledger.source.ne("PRO_FORMA")]
    result["ledger"] = (ledger.groupby("source", as_index=False).agg(amount=("amount", "sum"), lines=("amount", "size"))
                        .round(2).to_dict("records"))
    result["largest_lines"] = (ledger.sort_values("amount", key=abs, ascending=False)
                               .head(8)[["source", "gl_account", "amount"]].to_dict("records"))
    return result


def append_audit(lake, name, events, run_id):
    frame = pd.DataFrame(events)
    lake.append_parquet(lake.settings.lineage_bucket, name, frame)
    entries = dictionary.profile(f"lineage.{name}", frame, {}, run_id)
    lake.append_parquet(lake.settings.lineage_bucket, "data_dictionary", dictionary.table(dictionary.tag_pii(entries)))


def change_commentary(lake, body):
    flag = commentary_context(lake, body)
    action = body.get("action")
    draft = str(body.get("commentary") or "").strip()
    if action not in ("approve", "reset") or (action == "approve" and not 1 <= len(draft) <= 1200):
        raise ReviewError("Enter commentary before approving (up to 1,200 characters).")
    event = {"agency_id": flag["agency_id"], "gl_account": flag["gl_account"], "action": action,
             "commentary": draft if action == "approve" else "", "approver": approver(body),
             "approver_role": "Analyst", "approved_at": datetime.now(timezone.utc).isoformat()}
    run = json.loads(lake.get_bytes(lake.settings.gold_bucket, "_manifest.json"))
    append_audit(lake, "hs_variance_commentary", [event], run["run_id"])
    return event


def change_crosswalk(lake, body):
    original = active_reference(lake, CROSSWALK)
    if body.get("action") == "reset":
        updated = baseline_reference(lake, CROSSWALK)
    elif body.get("action") == "upload":
        raw = body.get("content")
        if not isinstance(raw, str) or not raw:
            raise ReviewError("Select a crosswalk CSV.")
        try:
            incoming = read_csv(raw.encode())
        except (ValueError, UnicodeError) as exc:
            raise ReviewError("The crosswalk file is not valid CSV.") from exc
        existing = read_csv(original)
        if list(incoming.columns) != list(existing.columns) or incoming.empty:
            raise ReviewError("Use the Kendrick template columns and include at least one row.")
        if not incoming.paycor_company.eq("PCY1170").all() or not incoming.effective_period.eq("2026-06").all():
            raise ReviewError("Use the company PCY1170 and its June 2026 conversion period.")
        employees = lake.read_parquet(lake.settings.silver_bucket, "paycor_employees").query("paycor_company == 'PCY1170'")
        old_ids = set(employees.loc[employees.end_reason.eq("Converted to branch ID"), "employee_id"])
        new_ids = set(employees.loc[employees.start_period.eq("2026-06"), "employee_id"])
        if not set(incoming.legacy_employee_id) <= old_ids or not set(incoming.branch_employee_id) <= new_ids:
            raise ReviewError("Each identifier must match an eligible Kendrick conversion record.")
        combined = pd.concat([existing, incoming], ignore_index=True)
        if any(combined.duplicated(["paycor_company", c]).any() for c in ("legacy_employee_id", "branch_employee_id")):
            raise ReviewError("Crosswalk identifiers must be one-to-one and not already mapped.")
        updated = combined.to_csv(index=False).encode()
    else:
        raise ReviewError("Unknown crosswalk action.")
    if updated == original:
        raise ReviewError("The baseline crosswalk is already active.")
    result = run_abry(lake, f"employee_crosswalk_{body['action']}", overrides={CROSSWALK: updated})
    lake.put_bytes(lake.settings.registry_bucket, ACTIVE[CROSSWALK], updated)
    return result


def review_flag(lake, body):
    agency, account, action = (body.get(k) for k in ("agency_id", "account", "action"))
    reason = str(body.get("reason") or "").strip()
    if action not in ("resolve", "reopen") or (action == "resolve" and not reason):
        raise ReviewError("Provide a reason when resolving a heat-map flag.")
    flags = lake.read_parquet(lake.settings.gold_bucket, HEATMAP)
    if not (flags.agency_id.eq(agency) & flags.gl_account.eq(account) & flags.classification.eq("Needs review")).any():
        raise ReviewError("Select a heat-map flag that needs review.")
    event = {"agency_id": agency, "gl_account": account, "action": action, "reason": reason,
             "reviewed_at": datetime.now(timezone.utc).isoformat(), "reviewed_by": "Analyst"}
    lake.append_parquet(lake.settings.lineage_bucket, "abry_heatmap_reviews", pd.DataFrame([event]))
    return event


def run_abry(lake, trigger, overrides=None):
    settings = lake.settings
    root = Path(settings.abry_dir)
    lake.ensure_buckets()
    rec = LineageRecorder(emit_url=settings.openlineage_url, trigger=trigger)
    now = datetime.now(timezone.utc)
    meta = {"_run_id": rec.run_id, "_processed_at": now.isoformat()}
    fresh = ops.arrivals(lake, rec.run_id, now)
    late = {r["source"] for r in fresh if r["status"] == "late"}
    frames, landed, versions, entries, checks = {}, {}, {}, [], []
    overrides = overrides or {}
    scoped = bool(overrides)
    if scoped:
        previous = json.loads(lake.get_bytes(settings.gold_bucket, "_manifest.json"))
        landed.update(previous["bronze"])

    def record(layer, name, frame, upstream, columns, description):
        dataset = f"{layer}.{name}"
        stored = frame.assign(**meta)
        lake.write_parquet(getattr(settings, f"{layer}_bucket"), name, stored)
        with rec.job(f"{layer}_{name}", layer, description) as job:
            for source in upstream:
                job.input(source)
            job.output(dataset, frame, columns=columns)
        entries.extend(dictionary.profile(dataset, stored, columns, rec.run_id))

    def landed_csv(name, relative, versioned=False):
        raw = (overrides[name] if name in overrides else active_reference(lake, name) if name in ACTIVE
               else (root / relative).read_bytes())
        key = f"{name}/delivery/{Path(relative).name}"
        if versioned:
            versions[name] = hashlib.sha256(raw).hexdigest()
            key = f"{name}/versions/{versions[name]}.csv"
        if name in late:
            try:
                raw = lake.get_bytes(settings.bronze_bucket, key)
            except ClientError as exc:
                if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
                    raise
        lake.put_bytes(settings.bronze_bucket, key, raw)
        frame = read_csv(raw)
        source = f"source.abry/{relative}" + (f"@{versions[name]}" if versioned else "")
        landed[name] = key
        record("bronze", name, frame, [source], {c: [(source, c, "Landed as supplied")] for c in frame},
               "Land versioned reference rules" if versioned else "Land Abry source delivery")
        return frame

    for name, relative in (GOVERNED if scoped else RAW | GOVERNED).items():
        frames[name] = landed_csv(name, relative, name in GOVERNED)
    if scoped:
        silver = {n: lake.read_parquet(settings.silver_bucket, n).drop(columns=list(meta)) for n in (*RAW, TB)}
    else:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as delivery:
            frames[TB] = land_trial_balances(root / "raw" / TB, frames["entity_master"], delivery.writestr)
        key = f"{TB}/delivery/{TB}.zip"
        lake.put_bytes(settings.bronze_bucket, key, archive.getvalue())
        landed[TB] = key
        source = f"source.abry/raw/{TB}"
        record("bronze", TB, frames[TB], [source], {c: [(source, c, "Read delivered file and identify layout")] for c in frames[TB]},
               "Land individual trial balances in original layouts")
        silver = normalize(frames)
    for name, frame in (() if scoped else silver.items()):
        upstream = f"bronze.{name}"
        columns = {c: [(upstream, c, "Normalize source delivery")] for c in frames[name]}
        columns["agency_id"] = [("bronze.entity_master", "agency_id", "Resolve legal entity")]
        if name == TB:
            columns["activity"] = [(upstream, "source_amount", "Difference signed YTD balances within the year; keep monthly activity as delivered")]
        record("silver", name, frame, [upstream, "bronze.entity_master"], columns, "Normalize Abry source delivery")
    refs = {name: read_csv((root / "gold" / f"{name}.csv").read_bytes())
            for name in (FACT, RECON, COMP, HEATMAP, WORKFLOW)}
    fact, pay, tip = mapped_expenses(silver, frames, versions)
    snapshots = ("mapping_change_log", "history_mapping_exceptions", BRIDGE_REFERENCE)
    for name in (*snapshots, HEATMAP, WORKFLOW):
        relative = BRIDGE if name == BRIDGE_REFERENCE else name
        frames[f"{name}_evidence"] = landed_csv(f"{name}_evidence", f"gold/{relative}.csv")
    bridge_summary, bridge_detail = comp_bridge(pay, silver["paycor_employees"], frames)
    outputs = {
        FACT: fact,
        "fact_close_detail_coverage": detail_coverage(silver["netsuite_gl"], fact),
        "fact_owned_prior_year": owned_comparison(fact, frames["entity_master"]),
        "fact_department_review": department_review(pay).assign(department_version=versions[DEPT_RULES],
            department_baseline=versions[DEPT_RULES] == hashlib.sha256(baseline_reference(lake, DEPT_RULES)).hexdigest()),
        RECON: reconciliation(silver["netsuite_gl"], fact),
        COMP: compensation_workbook(fact, pay, silver["planning_budget"], frames),
        HEATMAP: heatmap_flags(silver["netsuite_gl"], silver["planning_budget"], frames, refs[HEATMAP]),
        WORKFLOW: workflow(pay, tip, silver[TB], refs[WORKFLOW]),
        RESTATEMENT: restatement(pay, frames),
        BRIDGE: bridge_summary, BRIDGE_DETAIL: bridge_detail,
        "dim_agency": frames["entity_master"], "dim_account": frames["chart_of_accounts"],
        "fact_adobe_reclass": tip.loc[tip.vendor.eq("Adobe")].rename(columns={"gl_account": "to_gl"}).groupby(
                ["period", "agency_id", "from_gl", "to_gl", "rule_id"], as_index=False).amount.sum().round(2).assign(
                    mapping_version=versions["vendor_rules_approved"]),
        **{name: frames[f"{name}_evidence"] for name in snapshots},
    }
    approved = pay.loc[pay.period.eq(NOV) & pay.rule_id.str.endswith("-ANALYST")].copy()
    if not approved.empty:
        approved["item"] = approved.earnings_code + " " + approved.earnings_description
        approved = approved.drop_duplicates(["agency_id", "item"]).set_index(["agency_id", "item"]).gl_account
        workflow_table = outputs[WORKFLOW]
        target = workflow_table.set_index(["agency_id", "item"]).index.map(approved)
        applied = workflow_table.item_type.eq("Paycor earnings code") & pd.notna(target)
        workflow_table.loc[applied, "proposed_mapping"] = workflow_table.loc[applied].set_index(
            ["agency_id", "item"]).index.map(approved).map(frames["chart_of_accounts"].set_index("gl_account").standard_category)
        workflow_table.loc[applied, ["status", "evidence", "confidence"]] = ["Analyst approved", "Versioned Paycor rule", 1.0]
    rules = [(f"bronze.{name}", "rule_id", f"Apply registered rule version {versions[name]}")
             for name in ("entity_coa_mapping_approved", "paycor_earnings_code_mapping_approved", "vendor_rules_approved")]
    sources = {
        "fact_close_detail_coverage": ["silver.netsuite_gl", f"gold.{FACT}"],
        "fact_owned_prior_year": [f"gold.{FACT}", "bronze.entity_master"],
        "fact_department_review": ["silver.paycor_earnings", "bronze.department_codes",
                                   "bronze.department_routing", "bronze.department_approvals"],
        FACT: [f"silver.{n}" for n in (*RAW, TB)] + [f"bronze.{n}" for n in GOVERNED],
        RECON: ["silver.netsuite_gl", f"gold.{FACT}"],
        COMP: [f"gold.{FACT}", "silver.paycor_earnings", "silver.planning_budget"],
        HEATMAP: ["silver.netsuite_gl", "silver.planning_budget", f"bronze.{HEATMAP}_evidence"],
        WORKFLOW: ["silver.paycor_earnings", "silver.tipalti_bills", f"silver.{TB}", f"bronze.{WORKFLOW}_evidence"],
        RESTATEMENT: ["silver.paycor_earnings", "bronze.paycor_earnings_code_mapping", "bronze.paycor_earnings_code_mapping_approved"],
        BRIDGE: [f"gold.{BRIDGE_DETAIL}"],
        BRIDGE_DETAIL: ["silver.paycor_earnings", "silver.paycor_employees", "bronze.employee_id_crosswalk",
                        "bronze.paycor_earnings_code_mapping_approved"],
        "dim_agency": ["bronze.entity_master"], "dim_account": ["bronze.chart_of_accounts"],
        "fact_adobe_reclass": ["silver.tipalti_bills", "bronze.vendor_rules_approved"],
    }
    for name, frame in outputs.items():
        inputs = sources.get(name, [f"bronze.{name}_evidence"])
        columns = {c: [(s, c, "Copy supplied reference") for s in inputs] for c in frame} if name in snapshots else {}
        if name == FACT:
            columns.update(rule_id=rules, mapping_version=rules,
                           department_rule=[("bronze.department_codes", "effective_to", "Detect an expired source department"),
                                            ("bronze.department_routing", "rule_id", "Apply effective department routing"),
                                            ("bronze.department_approvals", "rule_id", "Apply named agency approval")],
                           department_mapping_version=[("bronze.department_approvals", "approved_at",
                                                        f"Version {versions[DEPT_RULES]} records timestamped approvals")],
                           amount=[(f"silver.{n}", c, h) for n, c, h in (
                               ("paycor_earnings", "amount", "Use delivered Paycor earnings instead of journalled payroll"),
                               ("tipalti_bills", "amount", "Classify bill lines using vendor evidence"),
                               ("concur_expenses", "amount", "Reclass expense types from Concur"),
                               (TB, "activity", "Allocate normalized local-account activity"),
                               ("netsuite_gl", "amount", "Preserve manual journals and pro forma history"))])
        if name == "fact_owned_prior_year":
            columns.update(acquisition_month=[("bronze.entity_master", "acquisition_month", "Resolve start of ownership")],
                           prior_amount=[(f"gold.{FACT}", "amount", "Select prior month actual or pro forma by ownership")],
                           prior_basis=[(f"gold.{FACT}", "basis", "Label prior actual, pro forma or unavailable")])
        if name == WORKFLOW:
            columns["item"] = [("silver.paycor_earnings", "employee_id", "Concatenate delivered identifier for department review")]
        origin = ("synthetic_snapshot" if name in snapshots else
                  "reconstructed_with_supplied_evidence" if name in (WORKFLOW, HEATMAP) else "reconstructed")
        record("gold", name, frame.assign(_data_origin=origin), inputs, columns, origin.replace("_", " ").capitalize())
        checks.extend(contracts.evaluate(name, frame, rec.run_id))
    reports = [compare_reference(name, outputs[name], ref) for name, ref in refs.items()]
    reports.append(compare_reference(BRIDGE, bridge_summary, outputs[BRIDGE_REFERENCE]))
    alerts = ops.alerts(rec.run_id, fresh, checks, {})
    for name, frame in rec.tables().items():
        lake.append_parquet(settings.lineage_bucket, name, frame)
    baseline = {n: versions[n] == hashlib.sha256(baseline_reference(lake, n)).hexdigest() for n in ACTIVE}
    lake.append_parquet(settings.lineage_bucket, "abry_gold_reconciliation", pd.DataFrame(reports).assign(
        mapping_baseline=baseline[PAY_RULES], crosswalk_baseline=baseline[CROSSWALK],
        mapping_version=versions[PAY_RULES], **meta))
    lake.append_parquet(settings.lineage_bucket, "data_dictionary", dictionary.table(dictionary.tag_pii(entries)))
    lake.append_parquet(settings.lineage_bucket, "contract_checks", contracts.table(checks))
    lake.append_parquet(settings.lineage_bucket, "source_freshness", ops.table(fresh, ops.FRESHNESS_COLUMNS))
    lake.append_parquet(settings.lineage_bucket, "alerts", ops.table(alerts, ops.ALERT_COLUMNS))
    lake.put_bytes(settings.lineage_bucket, f"events/run_id={rec.run_id}/events.jsonl",
                   "\n".join(json.dumps(e) for e in rec.events).encode())
    summary = {"run_id": rec.run_id, "run_at": now.isoformat(), "bronze": landed,
               "silver": {n: len(f) for n, f in silver.items()}, "gold": {n: len(f) for n, f in outputs.items()},
               "mapping_versions": versions, "reconciliation": reports, "scope": next(iter(overrides), "full"),
               "dropped": {}, "enrichment": {}, "onboarded": {}, "onboarding_errors": {},
               "contracts_failed": [r["dataset"] for r in checks if r["status"] == "fail"],
               "trigger": trigger, "alerts": alerts}
    lake.put_bytes(settings.gold_bucket, "_manifest.json", json.dumps(summary).encode())
    return summary
