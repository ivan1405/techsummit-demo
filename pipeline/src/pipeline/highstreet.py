import pandas as pd


def detail_coverage(gl, fact):
    ledger = gl.loc[gl.posting_period.between("2025-12", "2026-11") & gl.source.ne("PRO_FORMA")]
    mapped = fact.loc[fact.period.between("2025-12", "2026-11") & fact.basis.eq("Actual")]
    rows = []
    for stage, frame, is_detail in (
        ("NetSuite as reported", ledger, ledger.source.ne("TB_IMPORT")),
        ("Mapped including Paycor", mapped, mapped.detail_level.eq("Transaction detail")),
    ):
        detail, total = frame.loc[is_detail, "amount"].sum(), frame.amount.sum()
        rows.append({"stage": stage, "detail_pct": round(100 * detail / total, 2),
                     "account_total_pct": round(100 * (total - detail) / total, 2)})
    return pd.DataFrame(rows)


def owned_comparison(fact, entities):
    acquisition = entities.set_index("agency_id").acquisition_month
    selected = fact.loc[fact.period.between("2024-12", "2026-11")].copy()
    effective_month = selected.agency_id.map(acquisition)
    owned = selected.period.ge(effective_month)
    scoped = selected.loc[(owned & selected.basis.eq("Actual")) | (~owned & selected.basis.eq("Pro forma"))]
    totals = scoped.groupby(["agency_id", "period", "basis"], as_index=False).amount.sum()
    current = totals.loc[totals.period.ge("2025-12") & totals.basis.eq("Actual"), ["agency_id", "period", "amount"]]
    prior = totals.loc[totals.period.lt("2025-12")].rename(columns={"period": "prior_period", "basis": "prior_basis", "amount": "prior_amount"})
    current = current.assign(prior_period=(pd.PeriodIndex(current.period, freq="M") - 12).astype(str))
    result = current.merge(prior, how="left", on=["agency_id", "prior_period"], validate="one_to_one")
    result["prior_basis"] = result.prior_basis.fillna("Unavailable")
    return result.rename(columns={"amount": "current_amount"}).assign(acquisition_month=result.agency_id.map(acquisition),
        change=lambda x: (x.current_amount - x.prior_amount).round(2))


def route_departments(pay, routing, codes, approvals):
    pay = pay.assign(department_rule="", department_mapping_version="")
    retirement = codes.set_index("department_code").effective_to
    dates = pay.period + "-01"
    ends = pay.department_code.map(retirement).fillna("")
    for rule in routing.itertuples():
        target = codes.set_index("department_code").loc[rule.department]
        use = (pay.department_code.eq(rule.source_department) & pay.department_rule.eq("") &
               ends.ne("") & dates.gt(ends) & dates.ge(rule.effective_from) & dates.ge(target.effective_from))
        if target.effective_to:
            use &= dates.le(target.effective_to)
        if rule.effective_to:
            use &= dates.le(rule.effective_to)
        if rule.match_title:
            use &= pay.job_title.str.contains(rule.match_title, regex=True, na=False)
        pay.loc[use, ["department", "department_rule"]] = [rule.department, rule.rule_id]
    for rule in approvals.itertuples():
        use = (pay.agency_id.eq(rule.agency_id) & pay.department_rule.eq(rule.rule_id) &
               pay.period.ge(rule.effective_period))
        pay.loc[use, "department_rule"] = f"{rule.rule_id}-{rule.agency_id}"
    return pay


def structure_changes(keyed, key, continuing):
    assignments = (keyed.sort_values("period").loc[keyed.department.ne("")]
                   .drop_duplicates([*key, "year"], keep="last")
                   .pivot(index=key, columns="year", values="department").reindex(columns=["2025", "2026"]))
    observed = assignments.dropna()
    moved = observed.loc[observed["2025"].ne(observed["2026"]) & observed.index.isin(continuing)].reset_index()
    return moved[key].assign(bucket="Structure changes (moved branch or department)", q3_2025=0.0, q3_2026=0.0)
