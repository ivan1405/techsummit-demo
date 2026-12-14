"""Data dictionary: business description, type, profile and upstream lineage for every column.

Descriptions live here, next to the code that produces the columns; the pipeline profiles each
table it writes and stores the result as the `data_dictionary` lineage table.
"""

import re

import pandas as pd

from . import insurance_rebuild
from .lineage import ColumnLineage

METADATA = {
    "_source_uri": "Bronze object the row was read from (s3://bronze/...).",
    "_run_id": "Pipeline run that produced the row; joins to lineage_runs.run_id.",
    "_processed_at": "UTC timestamp at which the pipeline run processed the row.",
}

_ORDER = {
    "order_id": "Order identifier from the e-commerce platform.",
    "order_date": "Date the order was placed.",
    "customer_id": "Customer who placed the order; joins to customers.customer_id.",
    "product_id": "Product SKU.",
    "product_name": "Product display name.",
    "category": "Product category.",
    "quantity": "Units ordered.",
    "unit_price": "Price per unit in EUR.",
    "status": "Order status: delivered, shipped, cancelled or returned.",
}
_CUSTOMER = {
    "customer_id": "Customer identifier from the CRM.",
    "full_name": "Customer full name.",
    "email": "Customer contact email (personal data).",
    "country": "Customer country.",
    "segment": "Commercial segment: consumer, smb or enterprise.",
    "signup_date": "Date the customer registered.",
}
_REVIEW = {
    "review_id": "Review identifier.",
    "order_id": "Order the review refers to; joins to orders.order_id.",
    "product_id": "Reviewed product SKU.",
    "rating": "Star rating given by the customer.",
    "review_text": "Free-text review written by the customer.",
}
_RAW = " Raw text, as delivered by the source."

DESCRIPTIONS: dict[str, dict[str, str]] = {
    "bronze.orders": {c: d + _RAW for c, d in _ORDER.items()},
    "bronze.customers": {c: d + _RAW for c, d in _CUSTOMER.items()},
    "bronze.reviews": {c: d + _RAW for c, d in _REVIEW.items()},
    "silver.orders": {
        **_ORDER,
        "order_date": "Date the order was placed (parsed from mixed formats).",
        "unit_price": "Price per unit in EUR (currency symbols and comma decimals normalised).",
        "amount": "Order line amount in EUR: quantity × unit_price.",
    },
    "silver.customers": {
        **_CUSTOMER,
        "country": "Customer country as ISO-3166 alpha-2 code.",
        "email": "Customer contact email, lowercased (personal data).",
    },
    "silver.reviews": {
        **_REVIEW,
        "rating": "Star rating 1-5.",
        "sentiment": "AI-classified sentiment: positive, neutral or negative.",
        "topic": "AI-classified main topic (delivery, quality, price, support, ...).",
        "enrichment_method": "Classifier that produced sentiment/topic: llm or heuristic.",
    },
    "gold.sales": {
        **_ORDER,
        "customer_name": "Customer full name at order time.",
        "country": "Customer country (ISO-3166 alpha-2).",
        "segment": "Customer commercial segment.",
        "amount": "Order line amount in EUR.",
    },
    "gold.customer_360": {
        **_CUSTOMER,
        "country": "Customer country (ISO-3166 alpha-2).",
        "orders": "Completed orders (excludes cancelled and returned).",
        "revenue": "Completed revenue in EUR (excludes cancelled and returned).",
        "last_order_date": "Date of the most recent completed order.",
        "reviews": "Reviews written by the customer.",
        "avg_rating": "Average star rating given by the customer.",
        "negative_reviews": "Reviews classified as negative.",
    },
    "gold.product_performance": {
        "product_id": "Product SKU.",
        "product_name": "Product display name.",
        "category": "Product category.",
        "units_sold": "Units sold in completed orders.",
        "revenue": "Completed revenue in EUR.",
        "orders": "Completed orders containing the product.",
        "return_rate": "Share of the product's orders that were returned (0-1).",
        "reviews": "Reviews of the product.",
        "avg_rating": "Average star rating of the product.",
        "positive_share": "Share of reviews classified as positive (0-1).",
        "negative_share": "Share of reviews classified as negative (0-1).",
        "top_complaint": "Most frequent topic among negative reviews.",
    },
    "gold.daily_revenue": {
        "order_date": "Calendar day.",
        "country": "Customer country (ISO-3166 alpha-2).",
        "orders": "Completed orders that day.",
        "units": "Units sold in completed orders that day.",
        "revenue": "Completed revenue in EUR that day.",
    },
    "gold.review_insights": {
        **_REVIEW,
        "rating": "Star rating 1-5.",
        "customer_id": "Customer who wrote the review (via the order).",
        "customer_name": "Customer full name.",
        "country": "Customer country (ISO-3166 alpha-2).",
        "product_name": "Reviewed product name.",
        "category": "Reviewed product category.",
        "sentiment": "AI-classified sentiment: positive, neutral or negative.",
        "topic": "AI-classified main topic.",
        "enrichment_method": "Classifier that produced sentiment/topic: llm or heuristic.",
    },
}

_AGENCY_ID = "Canonical agency identifier; joins to dim_agency. HQ represents corporate activity."
_CARRIER_ID = "Canonical insurance carrier identifier; joins to dim_carrier."
_PRODUCER_ID = "Canonical producer identifier; joins to dim_producer."
_PERIOD = "Accounting month in YYYY-MM format; joins to dim_date."
_LOB = "Standard brokerage line of business, such as Personal Lines or Employee Benefits."
_SUB_LINE_CODE = "Standard coverage code; joins to dim_line_of_business."
_SUB_LINE = "Display name for the coverage within its line of business."
_YEAR = "Four-digit calendar year."
_PREMIUM = "Written insurance premium in USD before broker commissions."
_REVENUE_TYPE = "Brokerage income category: New Business, Renewal, Fee Income or Contingent Commission."
_PL_LINE = "Standard profit-and-loss line used to report operating expenses."
_EXPENSE_CLASS = "Operating or Non-recurring; only Operating expenses are deducted for adjusted EBITDA."
_GL_PREFIX = "Leading segment of the GL account number used to map expenses."
_ORIGIN = "Whether the table was reconstructed from source deliveries or imported as a synthetic snapshot."

_INSURANCE_GOLD = {
    "dim_agency": {
        "agency_id": _AGENCY_ID,
        "agency_name": "Fictional brokerage agency name.",
        "region": "US operating region used to group agency performance.",
        "state": "Two-letter US state code for the agency office.",
        "city": "City of the agency office.",
        "agency_profile": "Agency business profile, including the captive-conversion cohort.",
        "agency_president": "Fictional name of the agency president; tagged as personal data.",
        "acquisition_date": "Date the agency was acquired by the brokerage group.",
        "acquisition_cohort": "Calendar year of acquisition, used to compare deals from the same vintage.",
        "acquired_ttm_revenue": "Agency revenue in USD for the trailing 12 months at acquisition.",
        "acquired_ttm_ebitda": "Agency EBITDA in USD for the trailing 12 months at acquisition.",
        "ebitda_multiple": "Acquisition valuation expressed as a multiple of acquired trailing 12-month EBITDA.",
        "upfront_consideration": "Upfront purchase consideration in USD.",
        "earnout_max": "Maximum contingent earn-out payable in USD under the deal model.",
        "earnout_revenue_target_cagr": "Compound annual revenue growth target for the earn-out, expressed as a fraction.",
        "deal_model_y1_revenue": "Revenue in USD projected for Year 1 after acquisition.",
        "deal_model_y2_revenue": "Revenue in USD projected for Year 2 after acquisition.",
        "deal_model_y3_revenue": "Revenue in USD projected for Year 3 after acquisition.",
        "original_ams": "Agency management system (AMS) used at acquisition.",
        "ams_migration_date": "Date the agency migrated to Applied Epic, if a migration occurred.",
        "current_ams": "Agency management system used at the end of the dataset.",
        "integration_status": "Agency integration stage at the end of the dataset.",
    },
    "dim_carrier": {
        "carrier_id": _CARRIER_ID,
        "carrier_name": "Fictional name of the insurer underwriting the policies.",
        "carrier_type": "Carrier market classification used to group insurers.",
        "preferred_partner": "Whether the insurer is designated as a preferred carrier partner.",
    },
    "dim_date": {
        "period": _PERIOD,
        "month_start": "First calendar day of the accounting month.",
        "year": _YEAR,
        "quarter": "Calendar quarter label, Q1 to Q4.",
        "month_name": "Three-letter calendar month abbreviation.",
        "is_closed": "Whether the accounting month has closed; November 2026 is the last closed month in the demo.",
    },
    "dim_line_of_business": {
        "sub_line_code": _SUB_LINE_CODE,
        "line_of_business": _LOB,
        "sub_line": _SUB_LINE,
        "typical_new_commission_rate": "Indicative new-business commission as a fraction of written premium.",
        "typical_renewal_commission_rate": "Indicative renewal commission as a fraction of written premium.",
    },
    "dim_producer": {
        "producer_id": _PRODUCER_ID,
        "agency_id": _AGENCY_ID,
        "hire_date": "Date the producer joined the agency.",
        "termination_date": "Date the producer left the agency; blank when no departure is recorded.",
        "primary_line_of_business": "Producer's primary coverage segment; aligns with line_of_business.",
    },
    "fact_budget_monthly": {
        "period": _PERIOD,
        "agency_id": _AGENCY_ID,
        "budget_revenue": "Planned monthly brokerage revenue in USD.",
        "budget_operating_expense": "Planned monthly operating expense in USD.",
        "budget_agency_ebitda": "Planned agency EBITDA in USD: budget revenue less budget operating expense.",
    },
    "fact_carrier_loss_ratio_annual": {
        "year": _YEAR,
        "agency_id": _AGENCY_ID,
        "carrier_id": _CARRIER_ID,
        "written_premium": _PREMIUM,
        "loss_ratio": "Synthetic annual carrier loss ratio as a fraction; weight by written premium when combining records.",
    },
    "fact_client_retention_monthly": {
        "period": _PERIOD,
        "agency_id": _AGENCY_ID,
        "line_of_business": _LOB,
        "active_clients": "Clients active for the month, agency and line of business.",
        "new_clients": "Clients gained during the month.",
        "lost_clients": "Clients lost during the month.",
        "renewal_eligible_policies": "Policies eligible to renew in the month; denominator of policy retention.",
        "renewed_policies": "Eligible policies that renewed; numerator of policy retention.",
    },
    "fact_headcount_monthly": {
        "period": _PERIOD,
        "agency_id": _AGENCY_ID,
        "producers": "Active insurance producers counted for the agency and month.",
        "service_and_admin_staff": "Client-service and administrative staff counted for the agency and month.",
        "total_fte": "Monthly full-time equivalents, calculated as producers plus service and administrative staff.",
    },
    "fact_operating_expense_monthly": {
        "period": _PERIOD,
        "agency_id": _AGENCY_ID,
        "pl_line": _PL_LINE,
        "gl_account": _GL_PREFIX,
        "amount": "Net expense in USD for the agency, month and GL account.",
        "expense_class": _EXPENSE_CLASS,
    },
    "fact_producer_monthly": {
        "period": _PERIOD,
        "producer_id": _PRODUCER_ID,
        "agency_id": _AGENCY_ID,
        "book_revenue": "Monthly revenue in USD attributed to the producer's book of business.",
        "new_business_revenue": "Monthly new-business revenue in USD attributed to the producer.",
        "new_policies": "Number of new policies attributed to the producer in the month.",
    },
    "fact_revenue_monthly": {
        "period": _PERIOD,
        "agency_id": _AGENCY_ID,
        "line_of_business": _LOB,
        "sub_line_code": _SUB_LINE_CODE,
        "sub_line": _SUB_LINE,
        "carrier_id": _CARRIER_ID,
        "revenue_type": _REVENUE_TYPE,
        "written_premium": _PREMIUM,
        "revenue": "Brokerage commission and fee revenue in USD.",
        "policy_count": "Number of policy items represented by the revenue record.",
    },
}

_SOURCE_CODES = {
    "source_system": "Agency management system that supplied the record or uses this mapping rule.",
    "source_agency_code": "Agency identifier used by the source system, before mapping to the canonical agency.",
    "source_line_code": "Source coverage code or label, before mapping to the standard line of business.",
    "source_line_detail": "Optional source coverage detail that disambiguates a coarse source line.",
    "source_carrier": "Carrier alias or code used in the source, before mapping to the canonical carrier.",
    "source_txn_type": "Source transaction code, before mapping to the standard revenue type.",
}
_SILVER_AMS = {
    **_SOURCE_CODES,
    "period": _PERIOD,
    "premium_cents": "Written premium normalized to integer USD cents; blank source premiums remain unknown.",
    "revenue_cents": "Signed commission or fee normalized to integer USD cents, including chargebacks.",
    "policy_count": "Delivered policy count after removing exact duplicate rows.",
}
_GL_MAPPING_KEYS = {
    "gl_entity_code": "Source GL entity code, mapped to a canonical agency or HQ.",
    "gl_account_prefix": _GL_PREFIX,
}
_MAPPING_FIELDS = {
    **_SOURCE_CODES, **_GL_MAPPING_KEYS, "agency_id": _AGENCY_ID, "carrier_id": _CARRIER_ID,
    "sub_line_code": _SUB_LINE_CODE, "revenue_type": _REVENUE_TYPE,
    "pl_line": _PL_LINE, "expense_class": _EXPENSE_CLASS,
}
_BRONZE_AMS_FIELDS = {
    **_SOURCE_CODES,
    "period": "Accounting month, in the source system's delivered date format.",
    "premium_cents": "Written premium as delivered by the source; may be blank.",
    "revenue_cents": "Signed commission or fee as delivered by the source.",
    "policy_count": "Policy count reported on the source transaction.",
}
_BRONZE_AMS = {
    source: {raw: _BRONZE_AMS_FIELDS[field] for field, raw in zip(insurance_rebuild.AMS_INPUTS, columns)}
    for source, (_, _, columns, _) in insurance_rebuild.AMS.items()
}
_BRONZE_AMS["ezlynx_commissions"].update(
    line_detail=_SOURCE_CODES["source_line_detail"],
    carrier="Nested carrier object as delivered, including the source name used for alias mapping.",
    premium_cents="Written premium delivered in integer USD cents.",
    commission_cents="Signed commission delivered in integer USD cents.",
)
DESCRIPTIONS.update({
    **{f"gold.{name}": {**fields, "_data_origin": _ORIGIN} for name, fields in _INSURANCE_GOLD.items()},
    **{f"bronze.{name}_snapshot": fields for name, fields in _INSURANCE_GOLD.items()},
    **{f"bronze.{name}": fields for name, fields in _BRONZE_AMS.items()},
    **{f"silver.{name}": _SILVER_AMS for name in insurance_rebuild.AMS},
    **{f"bronze.{name}": {field: _MAPPING_FIELDS[field] for field in keys + values}
       for name, (keys, values) in insurance_rebuild.RULES.items()},
    f"bronze.{insurance_rebuild.GL}": {
        "entity_code": _GL_MAPPING_KEYS["gl_entity_code"],
        "fiscal_period": "Accounting month in the source GL's YYYY-PMM format.",
        "account_no": "Full account number as delivered by the GL.",
        "account_desc": "Account description as delivered by the GL.",
        "debit": "Debit amount in USD.",
        "credit": "Credit amount in USD, subtracted from the debit to calculate net expense.",
        "source": "GL source label identifying the posting or adjustment batch.",
    },
    f"silver.{insurance_rebuild.GL}": {
        **_GL_MAPPING_KEYS,
        "period": _PERIOD,
        "amount_cents": "Net GL expense in integer USD cents, calculated as debits less credits.",
    },
})

COLUMNS = ["run_id", "dataset", "layer", "column_name", "position", "data_type", "description", "null_pct",
           "distinct_count", "sample_values", "upstream", "transformation", "pii", "pii_origin"]

PII_PATTERNS = {
    "email": re.compile(r"(^|_)e_?mail(_|$)"),
    "name": re.compile(r"^(full_?name|first_?name|last_?name|surname|customer_name|contact_name|agency_president|name)$"),
    "phone": re.compile(r"(^|_)(phone|mobile|tel)(_|$)"),
    "address": re.compile(r"(^|_)(address|street|postcode|zip_?code)(_|$)"),
    "birth_date": re.compile(r"(^|_)(birth_?date|date_of_birth|dob)(_|$)"),
}
# Aggregates and hashes of personal data are not personal data themselves.
NOT_PROPAGATED = re.compile(r"(?<![a-z])(count|sum|avg|mean|min|max|hash)(?![a-z])", re.I)


def describe(dataset: str, column: str) -> str:
    return DESCRIPTIONS.get(dataset, {}).get(column) or METADATA.get(column, "")


def profile(dataset: str, df: pd.DataFrame, lineage: ColumnLineage, run_id: str,
            descriptions: dict[str, str] | None = None) -> list[dict]:
    """One dictionary row per column of a table, with its profile and direct upstream columns."""
    rows = []
    for pos, (col, dtype) in enumerate(df.dtypes.items()):
        values = df[col]
        samples = values.dropna().astype(str).drop_duplicates().head(3).tolist()
        sources = lineage.get(col, [])
        rows.append({
            "run_id": run_id,
            "dataset": dataset,
            "layer": dataset.split(".", 1)[0],
            "column_name": col,
            "position": pos,
            "data_type": "string" if str(dtype) in ("object", "str", "string") else str(dtype),
            "description": (descriptions or {}).get(col) or describe(dataset, col),
            "null_pct": round(float(values.isna().mean()) * 100, 1) if len(df) else 0.0,
            "distinct_count": int(values.nunique(dropna=True)),
            "sample_values": ", ".join(s[:40] for s in samples),
            "upstream": ", ".join(f"{d}.{c}" for d, c, _ in sources),
            "transformation": "; ".join(dict.fromkeys(how for _, _, how in sources)),
        })
    return rows


def table(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=COLUMNS)


def pii_tag(column: str) -> str:
    leaf = column.lower().rsplit(".", 1)[-1]
    return next((tag for tag, pattern in PII_PATTERNS.items() if pattern.search(leaf)), "")


def tag_pii(rows: list[dict]) -> list[dict]:
    """Tag personal data by column name and carry each tag downstream through column lineage; `pii_origin` is
    the most upstream column the personal data comes from."""
    by_ref = {f"{r['dataset']}.{r['column_name']}": r for r in rows}

    def resolve(r: dict, seen: frozenset = frozenset()) -> tuple[str, str]:
        if "pii" not in r:
            ref = f"{r['dataset']}.{r['column_name']}"
            tag, origin = (pii_tag(r["column_name"]), ref) if pii_tag(r["column_name"]) else ("", "")
            if not NOT_PROPAGATED.search(r.get("transformation") or ""):
                for u in (r.get("upstream") or "").split(", "):
                    if u in by_ref and u not in seen and (up := resolve(by_ref[u], seen | {ref}))[0]:
                        tag, origin = up
                        break
            r["pii"], r["pii_origin"] = tag, origin
        return r["pii"], r["pii_origin"]

    for r in rows:
        resolve(r)
    return rows
