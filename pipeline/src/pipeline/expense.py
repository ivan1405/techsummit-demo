"""Rebuild the expense-mapping demo from delivered ledgers and governed codebooks."""

import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from botocore.exceptions import ClientError

from . import bronze, contracts, dictionary, ops
from .lineage import LineageRecorder

RAW = {
    "erp_journal_lines": "raw/erp/erp_gl_journal_lines.csv",
    "trial_balance_ytd": "raw/trial_balances/tb_monthly_submissions_ytd.csv",
    "payroll_register": "raw/payroll/payroll_register.csv",
}
MAPS = ("branch_master", "consolidated_chart_of_accounts", "local_coa_mapping",
        "payroll_mapping", "job_title_mapping", "vendor_category_rules")
PNL, EXC, RECON = "fact_pnl_mapped_monthly", "fact_mapping_exceptions", "fact_reconciliation_monthly"
DERIVED = (PNL, EXC, RECON)
SNAPSHOTS = ("dim_account", "dim_branch", "dim_date", "fact_payroll_drivers_monthly", "fact_ap_spend_by_vendor_monthly")
PAY = ("base_pay", "commission_pay", "bonus_pay", "employer_taxes", "health_benefits", "retirement_match")
PAY_ACCOUNTS = frozenset(("5000", "5100", "5110", "5120", "5130", "5150", "5200", "5210", "5220"))
AS_OF = "2026-11"
SUGGESTIONS = {"6455": "6110", "62100": "6500", "466": "6100"}
PNL_KEYS = ["period", "branch_code", "account", "source", "detail_level", "mapping_rule_id", "review_required"]
EXC_COLUMNS = ["exception_id", "period", "branch_code", "source", "local_account", "local_account_name",
               "amount", "issue", "suggested_account", "confidence", "status"]


def read_csv(data):
    return pd.read_csv(io.BytesIO(data), dtype={key: str for key in
                       ("local_account", "account", "suggested_account", "if_account", "map_to_account")})


def normalize(frames):
    bm = frames["branch_master"]
    def identities(column):
        return bm.dropna(subset=[column]).set_index(column).branch_code

    erp = frames["erp_journal_lines"].copy()
    erp["branch_code"] = erp.entity.map(identities("erp_entity"))
    tb = frames["trial_balance_ytd"].copy()
    tb["branch_code"] = tb.submitter_code.map(identities("tb_submitter_code"))
    tb["template"] = tb.branch_code.map(bm.set_index("branch_code").local_coa_template)
    tb["balance"] = tb.ytd_debit - tb.ytd_credit
    tb = tb.sort_values(["branch_code", "local_account", "period"])
    tb["activity"] = tb.balance - tb.groupby(
        [tb.branch_code, tb.local_account, tb.period.str[:4]]).balance.shift().fillna(0)
    payroll = frames["payroll_register"].copy()
    payroll["branch_code"] = payroll.payroll_company_code.map(identities("payroll_company_code"))
    payroll["role"] = payroll.job_title.map(frames["job_title_mapping"].set_index("job_title").role)
    if any(f.branch_code.isna().any() for f in (erp, tb, payroll)) or payroll.role.isna().any():
        raise ValueError("A delivery contains an unknown branch or payroll job title.")
    return {"erp_journal_lines": erp, "trial_balance_ytd": tb, "payroll_register": payroll}


def build(silver, maps, policy="delivered", estimate=True):
    erp, tb, payroll = (silver[name].copy() for name in RAW)
    bm = maps["branch_master"]
    rev = set(maps["consolidated_chart_of_accounts"].query("pl_group == 'Revenue'").account)
    central = set(bm.loc[bm.central_payroll, "branch_code"])
    pnl, exceptions = [], []

    def issue(period, branch, source, local, name, amount, problem, suggested, confidence, status="Open"):
        exceptions.append((period, branch, source, local, name, round(amount, 2), problem, suggested,
                           confidence, status))

    pay = payroll.melt(id_vars=["period", "branch_code", "role"], value_vars=PAY,
                       var_name="earnings_type", value_name="amount")
    pay = pay.groupby(["period", "branch_code", "role", "earnings_type"], as_index=False).amount.sum()
    rules = maps["payroll_mapping"].fillna("")
    if policy == "as_reported":
        pay = pay.merge(rules, on=["role", "earnings_type"])
        pay = pay.loc[pay.effective_from.le(pay.period) & (pay.effective_to.eq("") | pay.effective_to.ge(pay.period))]
    else:
        pay = pay.merge(rules.loc[rules.effective_to.eq("")], on=["role", "earnings_type"], validate="many_to_one")
    reg_comp = pay.groupby(["period", "branch_code"]).amount.sum()
    pnl.extend((p, b, a, "Payroll register", "Transaction detail", r, False, v)
               for (p, b, a, r), v in pay.groupby(["period", "branch_code", "account", "rule_id"]).amount.sum().items())

    erp["rule_id"] = "ERP-GL"
    for rule in maps["vendor_category_rules"].dropna(subset=["if_account"]).itertuples():
        match = erp.account.eq(rule.if_account) & erp.vendor_category.eq(rule.vendor_category)
        for (p, b), v in erp.loc[match].groupby(["fiscal_period", "branch_code"]).amount.sum().items():
            issue(p, b, "ERP", rule.if_account, "Other G&A (software vendor)", v, "Miscoded software invoices",
                  rule.map_to_account, .98, f"Auto-resolved (rule {rule.rule_id})")
        erp.loc[match, ["account", "rule_id"]] = [rule.map_to_account, rule.rule_id]
    erp["natural"] = erp.amount.where(~erp.account.isin(rev), -erp.amount)
    erp_comp = erp.loc[erp.account.isin(PAY_ACCOUNTS)].groupby(["fiscal_period", "branch_code"]).natural.sum()
    kept = erp.loc[~(erp.account.isin(PAY_ACCOUNTS) & erp.branch_code.isin(central))]
    for (p, b, a, s, r), v in kept.groupby(["fiscal_period", "branch_code", "account", "source", "rule_id"]).natural.sum().items():
        summary = s == "CONVERSION_SUMMARY"
        pnl.append((p, b, a, "ERP conversion summary" if summary else "ERP",
                    "Summary only" if summary else "Transaction detail", r, False, v))

    lookup = {}
    for rule in maps["local_coa_mapping"].fillna("").itertuples():
        lookup.setdefault((rule.template, rule.local_account), []).append(rule)
    tb_comp = {}
    for row in tb.itertuples():
        p, b, local = row.period, row.branch_code, row.local_account
        candidates = lookup.get((row.template, local), ())
        if policy == "current":
            candidates = [m for m in candidates if not m.effective_to and
                          (not m.rule_id.startswith("CM-APPROVED-") or m.effective_from <= p)]
        else:
            candidates = [m for m in candidates if m.effective_from <= p <= (m.effective_to or "9999-12")]
        rules = [m for m in candidates if m.branch_override == b] or [m for m in candidates if not m.branch_override]
        if not rules:
            issue(p, b, "Trial balance", local, row.local_account_name, row.activity,
                  "Local account not in mapping", SUGGESTIONS.get(local, ""), .86)
            pnl.append((p, b, "9999", "Trial balance", "Summary only", "UNMAPPED", True, row.activity))
        for m in rules:
            v = row.activity * m.allocation_share * (-1 if m.account in rev else 1)
            if m.account in PAY_ACCOUNTS:
                tb_comp[p, b] = tb_comp.get((p, b), 0) + v
                if b in central:
                    continue
            pnl.append((p, b, m.account, "Trial balance", "Summary only", m.rule_id, False, v))

    late = sorted(set(bm.loc[~bm.erp_integrated, "branch_code"]) - set(tb.loc[tb.period.eq(AS_OF), "branch_code"]))
    prev = str(pd.Period(AS_OF, freq="M") - 1)
    for branch in late if estimate else ():
        prior = [r for r in pnl if r[0] == prev and r[1] == branch and r[3] == "Trial balance"]
        for r in prior:
            pnl.append((AS_OF, branch, r[2], "Estimate (TB not received)", "Summary only", "EST-PRIOR-MONTH", True, r[-1]))
        issue(AS_OF, branch, "Trial balance", "", "", sum(r[-1] for r in prior if r[2] not in rev),
              "Trial balance not received", "Accrue from prior month", None)

    recon = []
    for (p, b), register in reg_comp.items():
        ledger = erp_comp.get((p, b), tb_comp.get((p, b)))
        if b == "HQ" or ledger is None:
            continue
        variance = ledger - register
        pct = variance / register if register else 0
        broken = abs(pct) > .03
        recon.append((p, b, round(ledger, 2), round(register, 2), round(variance, 2),
                      round(pct, 4), "Break" if broken else "OK"))
        if broken:
            issue(p, b, "Reconciliation", "", "Compensation per ledger vs payroll register", variance,
                  "Reconciliation break >3%", "Investigate accrual / timing", None,
                  "Resolved" if p < "2026-09" else "Open")

    fact = pd.DataFrame(pnl, columns=[*PNL_KEYS, "amount"]).groupby(PNL_KEYS, as_index=False).amount.sum()
    fact["amount"] = fact.amount.round(2)
    exc = pd.DataFrame(exceptions, columns=EXC_COLUMNS[1:])
    exc.insert(0, "exception_id", [f"EX-{i:05d}" for i in range(1, len(exc) + 1)])
    rec = pd.DataFrame(recon, columns=["period", "branch_code", "ledger_compensation",
                       "payroll_register_compensation", "variance", "variance_pct", "status"])
    return {PNL: fact, EXC: exc, RECON: rec}


def compare(name, actual, expected):
    def comparable(df):
        df = df[expected.columns].drop(columns=["exception_id"], errors="ignore")
        return df.fillna({c: "" for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])}).sort_values(
            list(df.columns)).reset_index(drop=True)
    try:
        pd.testing.assert_frame_equal(comparable(actual), comparable(expected), check_dtype=False, check_exact=True)
        passed = True
    except AssertionError:
        passed = False
    return {"table": name, "actual_rows": len(actual), "expected_rows": len(expected), "passed": passed}


def run_expense(lake, trigger, local_override=None, tb_override=None):
    settings = lake.settings
    root = Path(settings.expense_dir)
    lake.ensure_buckets()
    rec = LineageRecorder(emit_url=settings.openlineage_url, trigger=trigger)
    now = datetime.now(timezone.utc)
    freshness = ops.arrivals(lake, rec.run_id, now)
    late = {row["source"] for row in freshness if row["status"] == "late"}
    frames, landed, versions, entries, checks = {}, {}, {}, [], []
    meta = {"_run_id": rec.run_id, "_processed_at": now.isoformat()}

    scoped = local_override is not None
    previous = json.loads(lake.get_bytes(settings.gold_bucket, "_manifest.json")) if scoped else None

    def job_frame(job_name, layer, name, frame, description, upstream, columns, notes=None, write=True):
        dataset = f"{layer}.{name}"
        with rec.job(job_name, layer, description) as job:
            for source in upstream:
                job.input(source)
            stored = frame.assign(**meta)
            if write:
                lake.write_parquet(getattr(settings, f"{layer}_bucket"), name, stored)
            job.output(dataset, frame, columns=columns)
        entries.extend(dictionary.profile(dataset, stored, columns, rec.run_id, notes))

    for name, relative in {**RAW, **{n: f"mapping/{n}.csv" for n in MAPS},
                            **{n: f"gold/{n}.csv" for n in SNAPSHOTS}}.items():
        raw = active_local(lake) if name == "local_coa_mapping" else (root / relative).read_bytes()
        if name == "local_coa_mapping" and scoped:
            raw = local_override
        if name in MAPS:
            version = versions[name] = hashlib.sha256(raw).hexdigest()
            key = f"{name}/versions/{version}.csv"
            source = f"source.expense/{relative}@{version}"
        elif scoped:
            key = previous["bronze"][name]
            source = f"source.expense/{relative}"
        else:
            key = f"{name}/ingested_at={now:%Y%m%dT%H%M%S%fZ}/{Path(relative).name}"
            source = f"source.expense/{relative}"
            if name in late:
                try:
                    key = lake.latest_key(settings.bronze_bucket, f"{name}/ingested_at=")
                    raw = lake.get_bytes(settings.bronze_bucket, key)
                except FileNotFoundError:
                    pass
        if not scoped or name == "local_coa_mapping":
            lake.put_bytes(settings.bronze_bucket, key, raw)
        landed[name] = key
        frames[name] = frame = read_csv(lake.get_bytes(settings.bronze_bucket, key))
        columns = {col: [(source, col, "Landed as delivered")] for col in frame}
        with rec.job(f"bronze_{name}", "bronze", "Land expense delivery or versioned reference") as job:
            job.input(source, len(frame))
            job.output(f"bronze.{name}", frame, columns=columns)
        entries.extend(dictionary.profile(f"bronze.{name}", frame, columns, rec.run_id))

    upload = active_tb(lake) if tb_override is None else tb_override
    if upload:
        version = hashlib.sha256(upload).hexdigest()
        key = f"trial_balance_seed/versions/{version}.csv"
        lake.put_bytes(settings.bronze_bucket, key, upload)
        source = f"source.expense/upload/{version}.csv"
        seed = read_csv(upload)
        with rec.job("bronze_trial_balance_seed", "bronze", "Land validated late trial-balance submission") as job:
            job.input(source, len(seed))
            job.output("bronze.trial_balance_seed", seed, columns={c: [(source, c, "Landed as uploaded")] for c in seed})
        frames["trial_balance_ytd"] = pd.concat([frames["trial_balance_ytd"], seed], ignore_index=True)

    silver = ({n: lake.read_parquet(settings.silver_bucket, n).drop(columns=list(meta)) for n in RAW}
              if scoped else normalize(frames))
    for name, frame in silver.items():
        columns = {c: [(f"bronze.{name}", c, "Typed delivery")] for c in frames[name]}
        identity = {"erp_journal_lines": "entity", "trial_balance_ytd": "submitter_code",
                    "payroll_register": "payroll_company_code"}[name]
        columns["branch_code"] = [(f"bronze.{name}", identity, "Look up canonical branch"),
                                  ("bronze.branch_master", "branch_code", "Canonical branch crosswalk")]
        inputs = [f"bronze.{name}", "bronze.branch_master"]
        if name == "trial_balance_ytd":
            if upload:
                inputs.append("bronze.trial_balance_seed")
                for c in seed:
                    columns[c].append(("bronze.trial_balance_seed", c, "Append missing submission"))
            columns["template"] = [("bronze.branch_master", "local_coa_template", "Select branch chart template")]
            columns["balance"] = [(f"bronze.{name}", c, "YTD debit less credit") for c in ("ytd_debit", "ytd_credit")]
            if upload:
                columns["balance"] += [("bronze.trial_balance_seed", c, "YTD debit less credit") for c in ("ytd_debit", "ytd_credit")]
            columns["activity"] = [(f"silver.{name}", "balance", "Subtract prior YTD balance within branch, account and year")]
        if name == "payroll_register":
            inputs.append("bronze.job_title_mapping")
            columns["role"] = [("bronze.job_title_mapping", "role", "Map delivered job title to payroll role"),
                               (f"bronze.{name}", "job_title", "Delivered payroll title")]
        job_frame(f"silver_{name}", "silver", name, frame, "Normalize expense delivery", inputs, columns, write=not scoped)

    outputs = build(silver, frames)
    reports = [compare(n, frame, read_csv((root / "gold" / f"{n}.csv").read_bytes())) for n, frame in outputs.items()]
    baseline = versions["local_coa_mapping"] == hashlib.sha256(base_local(lake)).hexdigest()
    if baseline and not upload and not all(r["passed"] for r in reports):
        raise ValueError(f"Expense rebuild did not match supplied Gold: {reports}")
    historic_silver = {n: f.loc[f[("fiscal_period" if n == "erp_journal_lines" else "period")].str.startswith("2024")]
                       for n, f in silver.items()}
    def totals(policy):
        return build(historic_silver, frames, policy=policy, estimate=False)[PNL].groupby("account").amount.sum().round(2)
    restatement = "fact_pnl_restatement_2024"
    outputs[restatement] = pd.concat([totals("as_reported").rename("as_reported"),
                                      totals("current").rename("restated")], axis=1).fillna(0).reset_index()
    rules = [(f"bronze.{m}", "rule_id", f"Apply version {versions[m]}")
             for m in ("local_coa_mapping", "payroll_mapping", "vendor_category_rules")]
    value_inputs = [("silver.erp_journal_lines", "amount", "Credit revenue is negated; expenses retain their sign"),
                    ("silver.trial_balance_ytd", "activity", "Apply dated allocations or branch overrides"),
                    *[("silver.payroll_register", c, "Register supersedes ledger payroll where available") for c in PAY]]
    inputs = [f"silver.{n}" for n in RAW] + [f"bronze.{n}" for n in MAPS]
    for name, frame in {**outputs, **{n: frames[n] for n in SNAPSHOTS}}.items():
        if name in (*DERIVED, restatement):
            columns = {c: [*value_inputs, *rules] for c in ("amount", "variance", "variance_pct") if c in frame}
            if name == PNL:
                frame = outputs[name] = frame.assign(mapping_version=frame.mapping_rule_id.map(
                    lambda r: versions["local_coa_mapping"] if r.startswith("CM-") or r in ("UNMAPPED", "EST-PRIOR-MONTH")
                    else versions["payroll_mapping"] if r.startswith("PR-") else versions["vendor_category_rules"]
                    if r.startswith("VR-") else versions["consolidated_chart_of_accounts"]))
                columns.update(mapping_rule_id=rules, mapping_version=rules,
                               account=[*[(ds, "account" if "vendor" not in ds else "map_to_account", how)
                                          for ds, _, how in rules],
                                        ("silver.erp_journal_lines", "account", "Direct ERP account")])
            if name == restatement:
                columns = {c: [*value_inputs, *rules] for c in ("as_reported", "restated")}
            upstream, desc, origin = inputs, "Rebuilt from expense deliveries and versioned mapping rules", "reconstructed"
        else:
            upstream, desc, origin = [f"bronze.{name}"], "Supplied synthetic reference snapshot", "synthetic_snapshot"
            columns = {c: [(upstream[0], c, "Direct copy from supplied snapshot")] for c in frame}
        job_frame(f"gold_{name}", "gold", name, frame.assign(_data_origin=origin), desc, upstream, columns,
                  {"_data_origin": desc}, write=not scoped or name not in SNAPSHOTS)
        checks.extend(contracts.evaluate(name, frame, rec.run_id))

    lake.put_bytes(settings.lineage_bucket, f"events/run_id={rec.run_id}/events.jsonl",
                   "\n".join(json.dumps(e) for e in rec.events).encode())
    for name, frame in rec.tables().items():
        lake.append_parquet(settings.lineage_bucket, name, frame)
    lake.append_parquet(settings.lineage_bucket, "expense_gold_reconciliation", pd.DataFrame(reports).assign(
        baseline=baseline, tb_uploaded=bool(upload), local_mapping_version=versions["local_coa_mapping"], **meta))
    lake.append_parquet(settings.lineage_bucket, "data_dictionary", dictionary.table(dictionary.tag_pii(entries)))
    lake.append_parquet(settings.lineage_bucket, "contract_checks", contracts.table(checks))
    alerts = ops.alerts(rec.run_id, freshness, checks, {})
    lake.append_parquet(settings.lineage_bucket, "source_freshness", ops.table(freshness, ops.FRESHNESS_COLUMNS))
    lake.append_parquet(settings.lineage_bucket, "alerts", ops.table(alerts, ops.ALERT_COLUMNS))
    summary = {"run_id": rec.run_id, "run_at": now.isoformat(), "bronze": landed,
               "silver": {k: len(v) for k, v in silver.items()},
               "gold": {**{n: len(frames[n]) for n in SNAPSHOTS}, **{n: len(v) for n, v in outputs.items()}},
               "mapping_versions": versions, "reconciliation": reports, "scope": "local_mapping" if scoped else "full",
               "dropped": {}, "enrichment": {}, "onboarded": {}, "onboarding_errors": {},
               "contracts_failed": [r["dataset"] for r in checks if r["status"] == "fail"],
               "trigger": trigger, "alerts": alerts}
    lake.put_bytes(settings.gold_bucket, "_manifest.json", json.dumps(summary).encode())
    return summary


ACTIVE_LOCAL = "expense/active_local_mapping.json"
ACTIVE_TB = "expense/active_trial_balance.csv"


class ApprovalError(ValueError):
    pass


def active_tb(lake):
    try:
        return lake.get_bytes(lake.settings.registry_bucket, ACTIVE_TB)
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise
        return b""


def change_trial_balance(lake, body):
    previous = active_tb(lake)
    action = body.get("action")
    if action == "reset" and previous:
        candidate = b""
    elif action == "upload" and not previous:
        candidate = (body.get("content") or "").encode()
        if not candidate or len(candidate) > 50_000:
            raise ApprovalError("Upload a trial-balance CSV under 50 KB.")
        try:
            seed = read_csv(candidate)
        except (ValueError, UnicodeError) as exc:
            raise ApprovalError("The uploaded file is not a valid CSV.") from exc
        baseline = read_csv((Path(lake.settings.expense_dir) / RAW["trial_balance_ytd"]).read_bytes())
        if set(seed) != set(baseline) or seed.empty or seed.isna().any().any() or not seed.period.eq(AS_OF).all():
            raise ApprovalError("Use all original trial-balance columns and only November 2026 rows.")
        codes = seed.submitter_code.unique()
        if len(codes) != 1 or baseline.loc[baseline.period.eq(AS_OF), "submitter_code"].isin(codes).any():
            raise ApprovalError("Upload one branch whose November submission is missing.")
        prior = baseline.loc[baseline.submitter_code.isin(codes) & baseline.period.eq("2026-10")]
        if prior.empty or seed.local_account.duplicated().any() or set(prior.local_account) != set(seed.local_account):
            raise ApprovalError("Include each prior-month local account exactly once.")
        amounts = seed[["ytd_debit", "ytd_credit"]].apply(pd.to_numeric, errors="coerce")
        if not (amounts.ge(0) & amounts.le(1e12)).all().all():
            raise ApprovalError("YTD debit and credit must be nonnegative finite USD amounts.")
    else:
        raise ApprovalError("Reset the current seed before uploading another, or upload one before resetting.")
    result = run_expense(lake, f"trial_balance_{action}", tb_override=candidate)
    lake.put_bytes(lake.settings.registry_bucket, ACTIVE_TB, candidate)
    return result


def base_local(lake):
    return (Path(lake.settings.expense_dir) / "mapping/local_coa_mapping.csv").read_bytes()


def active_local(lake):
    try:
        key = json.loads(lake.get_bytes(lake.settings.registry_bucket, ACTIVE_LOCAL))["key"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise
        return base_local(lake)
    return lake.get_bytes(lake.settings.bronze_bucket, key)


def review_break(lake, body):
    period, branch = body.get("period"), body.get("branch_code")
    action, reason = body.get("action"), (body.get("reason") or "").strip()
    breaks = lake.read_parquet(lake.settings.gold_bucket, EXC)
    matches = breaks.loc[breaks.period.eq(period) & breaks.branch_code.eq(branch)
                         & breaks.issue.eq("Reconciliation break >3%") & breaks.status.eq("Open")]
    if len(matches) != 1:
        raise ApprovalError("Select an open payroll reconciliation break.")
    bucket, table = lake.settings.lineage_bucket, "expense_reconciliation_reviews"
    try:
        history = lake.read_parquet(bucket, table)
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise
        history = pd.DataFrame(columns=["period", "branch_code", "action"])
    prior = history.loc[history.period.eq(period) & history.branch_code.eq(branch)]
    resolved = not prior.empty and prior.iloc[-1].action == "resolve"
    if action == "resolve" and (resolved or not 1 <= len(reason) <= 500):
        raise ApprovalError("Enter a resolution reason of up to 500 characters for an open break.")
    if action == "reset" and not resolved:
        raise ApprovalError("This break was not resolved in the demo.")
    if action not in ("resolve", "reset"):
        raise ApprovalError("Unknown reconciliation review action.")
    event = {"period": period, "branch_code": branch, "action": action,
             "reason": reason if action == "resolve" else "Restore delivered open status",
             "reviewed_at": datetime.now(timezone.utc).isoformat(), "reviewed_by": "Analyst (demo role)"}
    lake.append_parquet(bucket, table, pd.DataFrame([event]))
    return event


def change_mapping(lake, body):
    current = active_local(lake)
    baseline = base_local(lake)
    if hashlib.sha256(current).hexdigest() != body.get("expected_version"):
        raise ApprovalError("The mapping changed. Refresh and review the latest version.")
    action = body.get("action")
    if action == "reset":
        candidate = baseline
    elif action == "approve":
        local, target = body.get("local_account"), body.get("account")
        if local not in SUGGESTIONS:
            raise ApprovalError("Select a listed suspense account.")
        root = Path(lake.settings.expense_dir)
        coa = read_csv((root / "mapping/consolidated_chart_of_accounts.csv").read_bytes())
        if target not in set(coa.loc[~coa.pl_group.isin(["Revenue", "Suspense"]) & ~coa.account.isin(PAY_ACCOUNTS), "account"]):
            raise ApprovalError("Select a valid non-payroll expense account.")
        tb = lake.read_parquet(lake.settings.silver_bucket, "trial_balance_ytd")
        affected = tb.loc[tb.local_account.eq(local), ["template", "period", "local_account_name"]]
        if affected.empty:
            raise ApprovalError("This local account is not in the latest trial balance.")
        mapping = read_csv(current)
        if (mapping.local_account.eq(local) & mapping.template.isin(affected.template)).any():
            raise ApprovalError("This local account already has a rule.")
        rows = [{"rule_id": f"CM-APPROVED-{local}-{t}", "template": t, "local_account": local,
                 "local_account_name": d.local_account_name.iloc[0], "account": target, "allocation_share": 1.0,
                 "rule_type": "Direct", "effective_from": d.period.min(),
                 "note": "Analyst approved from suspense review"}
                for t, d in affected.groupby("template")]
        candidate = pd.concat([mapping, pd.DataFrame(rows)], ignore_index=True).to_csv(index=False).encode()
    else:
        raise ApprovalError("Unknown action.")
    if candidate == current:
        raise ApprovalError("The baseline is already active.")
    summary = run_expense(lake, f"local_mapping_{action}", local_override=candidate)
    version = summary["mapping_versions"]["local_coa_mapping"]
    lake.put_bytes(lake.settings.registry_bucket, ACTIVE_LOCAL, json.dumps(
        {"key": f"local_coa_mapping/versions/{version}.csv"}).encode())
    return summary


def suggestion_context(lake, local):
    if local not in SUGGESTIONS:
        raise ApprovalError("Select a listed suspense account.")
    settings = lake.settings
    root = Path(settings.expense_dir)
    codes = read_csv((root / "mapping/consolidated_chart_of_accounts.csv").read_bytes())
    chart = codes.loc[~codes.pl_group.isin(["Revenue", "Suspense"]) & ~codes.account.isin(PAY_ACCOUNTS),
                      ["account", "account_name", "pl_line"]]
    exceptions = lake.read_parquet(settings.gold_bucket, EXC)
    item = exceptions.loc[exceptions.status.eq("Open") & exceptions.local_account.eq(local)]
    if item.empty:
        raise ApprovalError("This local account has no open mapping exception.")
    name = item.local_account_name.iloc[0]
    words = {s.lower() for s in name.split()}
    rules = read_csv(active_local(lake))
    rules = rules.loc[rules.effective_to.isna() & rules.account.isin(chart.account)].copy()
    rules["similarity"] = rules.local_account_name.map(lambda s: len(words & {x.lower() for x in s.split()}))
    similar = rules.sort_values(["similarity", "account"], ascending=[False, True])
    similar = pd.concat([similar.loc[similar.similarity.gt(0)].head(8),
                         similar.loc[similar.account.eq(SUGGESTIONS[local])].head(4)])
    return {"local_account": local, "local_account_name": name, "dataset_suggestion": SUGGESTIONS[local],
            "chart": chart.to_dict("records"),
            "similar": similar[["template", "local_account_name", "account", "rule_type"]].drop_duplicates().to_dict("records")}
