"""Normalize AMS and GL deliveries, then apply reproducible codebook rules."""

import hashlib
import io
import json

import pandas as pd


REVENUE = "fact_revenue_monthly"
EXPENSE = "fact_operating_expense_monthly"
GL = "gl_operating_expense"
AMS = {
    "epic_commissions": ("Applied Epic", "raw/ams_applied_epic/epic_commission_extract.csv",
                         ("AgencyCode", "PostingPeriod", "LineOfBusinessCode", "CompanyCode", "TransType",
                          "WrittenPremium", "AgencyCommission", "PolicyCount"), "%Y%m"),
    "ams360_commissions": ("AMS360", "raw/ams_ams360/ams360_commission_statement.csv",
                           ("agency_no", "stmt_date", "lob_desc", "writing_co_name", "bus_type",
                            "written_prem", "comm_amt", "items"), "%m/%d/%Y"),
    "hawksoft_commissions": ("HawkSoft", "raw/ams_hawksoft/hawksoft_commissions.csv",
                             ("Office", "Month", "Coverage", "Carrier", "NewRenew",
                              "Premium_USD", "Commission_USD", "Count"), "%b-%Y"),
    "ezlynx_commissions": ("EZLynx", "raw/ams_ezlynx/ezlynx_commissions.jsonl",
                           ("account_id", "statement_month", "line", "carrier", "txn",
                            "premium_cents", "commission_cents", "policies"), "%Y-%m-%d"),
}
DELIVERIES = {**{key: spec[1] for key, spec in AMS.items()}, GL: "raw/gl/gl_opex_extract.csv"}
RULES = {
    "mapping_agency": (["source_system", "source_agency_code"], ["agency_id"]),
    "mapping_carrier": (["source_system", "source_carrier"], ["carrier_id"]),
    "mapping_line_of_business": (["source_system", "source_line_code", "source_line_detail"], ["sub_line_code"]),
    "mapping_transaction_type": (["source_system", "source_txn_type"], ["revenue_type"]),
    "mapping_gl_entity": (["gl_entity_code"], ["agency_id"]),
    "mapping_gl_account": (["gl_account_prefix"], ["pl_line", "expense_class"]),
}
CODEBOOKS = {name: f"mapping/{name}.csv" for name in RULES}
AMS_INPUTS = ("source_agency_code", "period", "source_line_code", "source_carrier",
              "source_txn_type", "premium_cents", "revenue_cents", "policy_count")
GL_INPUTS = {"gl_entity_code": "entity_code", "period": "fiscal_period",
             "gl_account_prefix": "account_no", "amount_cents": "debit"}
GL_TOLERANCE_CENTS = 1


def version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv(data):
    return pd.read_csv(io.BytesIO(data), dtype="string", keep_default_na=False)


def _cents(values):
    value = values.astype("string").str.replace(r"[$,]", "", regex=True).replace("", pd.NA)
    parts = value.str.extract(r"^(?P<sign>-?)(?P<units>\d+)(?:\.(?P<fraction>\d{1,2}))?$")
    if (value.notna() & parts.units.isna()).any():
        raise ValueError("Invalid currency value")
    return (parts.units.astype("Int64") * 100
            + parts.fraction.fillna("").str.ljust(2, "0").astype("Int64")) * parts.sign.map({"-": -1, "": 1}).astype("Int64")


def parse(source, data):
    if source == GL:
        delivery = _csv(data)
        deduped = delivery.drop_duplicates()
        frame = pd.DataFrame({
            "gl_entity_code": deduped.entity_code,
            "period": pd.to_datetime(deduped.fiscal_period, format="%Y-P%m").dt.strftime("%Y-%m"),
            "gl_account_prefix": deduped.account_no.str.split("-").str[0],
            "amount_cents": _cents(deduped.debit) - _cents(deduped.credit),
        })
        return frame, len(delivery) - len(deduped)

    system, _, columns, period_format = AMS[source]
    if source == "ezlynx_commissions":
        delivery = pd.read_json(io.BytesIO(data), lines=True, convert_dates=False)
        delivery["carrier"] = delivery.carrier.map(lambda item: item["name"] or "")
    else:
        delivery = _csv(data)
    deduped = delivery.drop_duplicates()
    frame = deduped.loc[:, list(columns)].copy()
    frame.columns = AMS_INPUTS
    frame["period"] = pd.to_datetime(frame.period, format=period_format).dt.strftime("%Y-%m")
    frame["source_system"] = system
    frame["source_line_detail"] = deduped["line_detail"].fillna("") if source == "ezlynx_commissions" else ""
    for col in ("premium_cents", "revenue_cents"):
        frame[col] = frame[col].astype("Int64") if source == "ezlynx_commissions" else _cents(frame[col])
    frame["policy_count"] = frame.policy_count.astype("Int64")
    return frame, len(delivery) - len(deduped)


def silver_columns(source):
    dataset = f"bronze.{source}"
    columns = (GL_INPUTS if source == GL else dict(zip(AMS_INPUTS, AMS[source][2])))
    lineage = {col: [(dataset, raw, "Parse and deduplicate source records")] for col, raw in columns.items()}
    if source == GL:
        lineage["amount_cents"].append((dataset, "credit", "Subtract credit from debit in integer cents"))
    if source == "ezlynx_commissions":
        lineage["source_line_detail"] = [(dataset, "line_detail", "Preserve supplied detail or blank")]
    return lineage


def codebook(name, data):
    keys, values = RULES[name]
    rules = _csv(data)
    rules[f"_{name}_rule"] = name + "@" + version(data) + "#" + (rules.index + 1).astype(str)
    # Ambiguous keys intentionally do not match any row; do not select the first candidate.
    return rules.drop_duplicates(keys, keep=False)[keys + values + [f"_{name}_rule"]]


def _map(frame, codebooks, names):
    for name in names:
        keys, _ = RULES[name]
        frame = frame.merge(codebooks[name], on=keys, how="left", validate="many_to_one")
    return frame


def rebuild_revenue(silver, mappings, lob):
    frame = _map(pd.concat([silver[s] for s in AMS], ignore_index=True), mappings, tuple(RULES)[:4])
    frame["carrier_id"] = frame.carrier_id.mask(frame.source_carrier.ne("") & frame.carrier_id.isna(),
                                                "UNRESOLVED_CARRIER")
    frame["sub_line_code"] = frame.sub_line_code.fillna("UNRESOLVED_LOB")
    if frame[["agency_id", "revenue_type", "revenue_cents"]].isna().any().any():
        raise ValueError("Revenue contains unmapped agency/transaction or missing commission")
    frame = frame.merge(lob[["sub_line_code", "line_of_business", "sub_line"]],
                        how="left", on="sub_line_code", validate="many_to_one")
    for col in ("line_of_business", "sub_line"):
        frame[col] = frame[col].fillna("Unresolved")
    grain = ["period", "agency_id", "line_of_business", "sub_line_code", "sub_line", "carrier_id", "revenue_type"]
    sums = frame.groupby(grain, dropna=False, sort=False)[["premium_cents", "revenue_cents", "policy_count"]]
    gold = sums.sum(min_count=1).reset_index()
    # A mixed group with any unknown premium remains unknown rather than publishing a partial amount.
    gold["premium_cents"] = gold.premium_cents.where(sums.count().premium_cents.to_numpy() == sums.size().to_numpy())
    gold["written_premium"] = gold.pop("premium_cents").astype("Float64") / 100
    gold["revenue"] = gold.pop("revenue_cents").astype("Float64") / 100
    return gold, frame


def rebuild_expense(silver, mappings):
    frame = _map(silver[GL], mappings, ("mapping_gl_entity", "mapping_gl_account"))
    if frame[["agency_id", "pl_line", "expense_class", "amount_cents"]].isna().any().any():
        raise ValueError("GL contains an unmapped entity/account or missing debit/credit")
    gold = frame.groupby(["period", "agency_id", "pl_line", "gl_account_prefix", "expense_class"], as_index=False,
                         sort=False).amount_cents.sum().rename(columns={"gl_account_prefix": "gl_account"})
    gold["amount"] = gold.pop("amount_cents").astype("Float64") / 100
    return gold, frame


FIELD_RULES = {
    REVENUE: {"agency_id": "mapping_agency", "carrier_id": "mapping_carrier", "sub_line_code": "mapping_line_of_business",
              "line_of_business": "mapping_line_of_business", "sub_line": "mapping_line_of_business",
              "revenue_type": "mapping_transaction_type"},
    EXPENSE: {"agency_id": "mapping_gl_entity", "gl_account": "mapping_gl_account",
              "pl_line": "mapping_gl_account", "expense_class": "mapping_gl_account"},
}


def rule_usage(table, mapped, mappings):
    for field, mapping in FIELD_RULES[table].items():
        rule_column = f"_{mapping}_rule"
        rows = mappings[mapping].set_index(rule_column)
        for rule, count in mapped[rule_column].value_counts().items():
            yield {"target_dataset": f"gold.{table}", "target_column": field, "rule_id": rule,
                   "rule": json.dumps(rows.loc[rule].to_dict(), sort_keys=True), "source_records": int(count)}


def coverage(mapped):
    candidate = mapped.source_carrier.ne("")
    unmatched = mapped.carrier_id.eq("UNRESOLVED_CARRIER").fillna(False)
    frame = mapped.assign(eligible=candidate, unresolved=unmatched)
    return frame.groupby("source_system", as_index=False)[["eligible", "unresolved"]].sum().to_dict("records")


def gold_columns(table, versions):
    if table == REVENUE:
        parsed = {"period": "period", "agency_id": "source_agency_code", "carrier_id": "source_carrier",
                  "sub_line_code": "source_line_code", "revenue_type": "source_txn_type", "revenue": "revenue_cents",
                  "written_premium": "premium_cents", "policy_count": "policy_count", "line_of_business": "source_line_code",
                  "sub_line": "source_line_code"}
        sources = AMS
    else:
        parsed = {"period": "period", "agency_id": "gl_entity_code", "pl_line": "gl_account_prefix",
                  "expense_class": "gl_account_prefix", "gl_account": "gl_account_prefix", "amount": "amount_cents"}
        sources = [GL]
    lineage = {field: [(f"silver.{src}", col, "Aggregate normalized source rows" if field not in FIELD_RULES[table]
                        else "Join on source-specific mapping key") for src in sources] for field, col in parsed.items()}
    for field, name in FIELD_RULES[table].items():
        keys, values = RULES[name]
        mapping_columns = [field] if field in values else ([values[0]] if table == REVENUE else keys)
        lineage[field] += [(f"bronze.{name}", col, f"Mapping CSV SHA-256 {versions[name]}; exact rules in insurance_rule_usage")
                           for col in mapping_columns]
    if table == REVENUE:
        for field in ("line_of_business", "sub_line"):
            lineage[field].append(("gold.dim_line_of_business", field, "Look up mapped sub_line_code"))
        lineage["sub_line_code"].append(("silver.ezlynx_commissions", "source_line_detail", "Match fee/class detail when present"))
    return lineage


def reconciliation(table, gold, reference):
    if table == REVENUE:
        value, keys = "revenue", ["period", "agency_id", "revenue_type"]
        excluded = gold.sub_line_code.eq("UNRESOLVED_LOB") | gold.carrier_id.eq("UNRESOLVED_CARRIER").fillna(False)
    else:
        value, keys = "amount", ["period", "agency_id", "gl_account"]
        excluded = pd.Series(False, index=gold.index)

    def sums(frame, group=keys, measure=value):
        cents = frame[measure].mul(100).round().astype("int64")
        return frame.assign(cents=cents).groupby(group, dropna=False).cents.sum()

    resolved = sums(gold.loc[~excluded])
    unresolved = sums(gold.loc[excluded])
    expected = sums(reference).subtract(unresolved, fill_value=0)
    delta = resolved.subtract(expected, fill_value=0)
    tolerance = GL_TOLERANCE_CENTS if table == EXPENSE else 0
    covered_delta = 0
    premium_delta = 0
    premium_excluded_groups = 0
    if table == REVENUE:
        covered_keys = [*keys, "sub_line_code", "carrier_id"]
        affected = pd.MultiIndex.from_frame(gold.loc[excluded, keys]).unique()
        actual = gold.loc[~pd.MultiIndex.from_frame(gold[keys]).isin(affected)]
        supplied = reference.loc[~pd.MultiIndex.from_frame(reference[keys]).isin(affected)]
        covered_delta = int(sums(actual, covered_keys).subtract(sums(supplied, covered_keys), fill_value=0).abs().sum())
        unknown = pd.MultiIndex.from_frame(gold.loc[gold.written_premium.isna(), keys]).unique()
        premium_excluded_groups = len(unknown)
        known_actual = gold.loc[~pd.MultiIndex.from_frame(gold[keys]).isin(unknown)]
        known_reference = reference.loc[~pd.MultiIndex.from_frame(reference[keys]).isin(unknown)]
        premium_delta = int(sums(known_actual, measure="written_premium").subtract(
            sums(known_reference, measure="written_premium"), fill_value=0).abs().sum())
    max_delta = int(delta.abs().max()) if len(delta) else 0
    return {"table": table, "comparison_grain": ", ".join(keys), "resolved_cents": int(resolved.sum()),
            "unresolved_cents": int(unresolved.sum()), "reference_cents": int(expected.sum()),
            "delta_cents": int(delta.sum()), "absolute_delta_cents": int(delta.abs().sum()),
            "max_grain_delta_cents": max_delta, "covered_grain_absolute_delta_cents": covered_delta,
            "known_premium_absolute_delta_cents": premium_delta, "missing_premium_comparison_groups": premium_excluded_groups,
            "tolerance_cents": tolerance, "passed": bool(abs(delta.sum()) <= tolerance
                                                         and max_delta <= tolerance and covered_delta == 0 and premium_delta == 0)}
