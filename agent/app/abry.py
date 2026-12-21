"""Vetted Gold queries for the Abry walkthrough."""

from typing import Literal

from langchain_core.tools import tool

from . import mcp_tools
from .insurance import Answer

MAPPED = "fact_expense_mapped_monthly"
HEATMAP = "fact_opex_heatmap_flags_2026_11"
WORKFLOW = "fact_mapping_workflow_2026_11"
COMP = "fact_comp_workbook_2026_11"
BRIDGE = "fact_comp_bridge_q3_2026_summary"
BRIDGE_REFERENCE = "fact_comp_bridge_q3_2026_reference"
BRIDGE_DETAIL = "fact_comp_bridge_q3_2026_by_employee"

QUESTIONS = {
    "mix": "What was the operating expense mix in the last 12 months?",
    "heatmap": "What did the November 2026 Other OpEx heat map flag?",
    "workflow": "What was the November mapping workflow match rate, and what needs review?",
    "contrast": "Which heat-map flags are reclassifications rather than real spend, and how does Bellamy Adobe compare?",
    "automation": "What share of this month was mapped automatically?",
    "ownership": "How does prior-year expense compare when we use actuals where owned and pro forma before acquisition?",
    "comp": "How many agencies were flagged in the November compensation workbook?",
    "bridge": "How does the employee ID crosswalk change the Q3 compensation bridge for Kendrick?",
    "adobe": "Why did Adobe move from Supplies to Other Software at Bellamy?",
}
QUERIES = {
    "automation": Answer("November monthly-close automation", (WORKFLOW,), f"""
        SELECT 'Total' AS item_type, count(*) AS items,
            count(*) FILTER(WHERE status='Proposed - needs review') AS needs_review,
            round(100.0 * count(*) FILTER(WHERE status LIKE 'Auto:%') / count(*),1) AS match_rate_pct,
            count(*) FILTER(WHERE status='Auto: approved rule') AS approved_rule_matches,
            count(*) FILTER(WHERE status LIKE 'Auto: AI proposal%') AS high_confidence_proposals,
            count(*) FILTER(WHERE status='Analyst approved') AS analyst_approved
        FROM gold.{WORKFLOW}
    """, "90% is the automation target. A high-confidence proposal is not an approval; only a human approves new rules."),
    "contrast": Answer("Real spend change vs. reclassification", (HEATMAP, "fact_adobe_reclass"), f"""
        WITH real AS (
            SELECT agency_name, gl_name, variance FROM gold.{HEATMAP}
            WHERE classification='Real change' ORDER BY abs(variance) DESC, agency_id, gl_account LIMIT 1
        ), adobe AS (
            SELECT period, from_gl, to_gl, round(sum(amount),2) AS amount FROM gold.fact_adobe_reclass
            WHERE agency_id='AG159' AND from_gl<>to_gl GROUP BY ALL ORDER BY period DESC LIMIT 1
        )
        SELECT 'Real change' AS comparison, agency_name AS agency, gl_name AS example, variance AS amount_usd FROM real
        UNION ALL SELECT 'Reclassification', 'Bellamy', 'Adobe ' || period || ': ' || from_gl || ' → ' || to_gl, amount FROM adobe
        UNION ALL SELECT 'Flag count: ' || classification, NULL, NULL, count(*) FROM gold.{HEATMAP} GROUP BY classification
    """, "The real-change amount is actual minus budget. Bellamy's Adobe amount moved from Supplies to Other Software without changing spend. Flag counts are counts, not dollars."),
    "ownership": Answer("Ownership-aware prior-year expense", ("fact_owned_prior_year",), """
        SELECT prior_basis, count(*) AS agency_months, min(acquisition_month) AS first_acquisition,
            max(acquisition_month) AS last_acquisition, round(sum(current_amount),2) AS current_usd,
            round(sum(prior_amount),2) AS prior_usd, round(sum(change),2) AS change_usd
        FROM gold.fact_owned_prior_year GROUP BY prior_basis ORDER BY prior_basis
    """, "For each current owned agency-month (December 2025–November 2026), use the prior-year actual if owned in that month; otherwise use PRO_FORMA. Missing prior data is labelled unavailable, never zero."),
    "mix": Answer("Last 12 months' expense mix", (MAPPED,), f"""
        WITH x AS (SELECT * FROM gold.{MAPPED} WHERE period BETWEEN '2025-12' AND '2026-11' AND basis='Actual')
        SELECT coalesce(expense_group,'Total') AS expense_group, round(sum(amount),2) AS amount_usd,
            round(100*sum(amount)/(SELECT sum(amount) FROM x),2) AS pct_of_total,
            round(100*sum(amount) FILTER(WHERE source<>'Trial balance')/sum(amount),2) AS transaction_detail_pct
        FROM x GROUP BY GROUPING SETS ((), (expense_group)) ORDER BY amount_usd DESC
    """, "December 2025–November 2026. Actuals only; pro forma history is excluded. Transaction detail includes Paycor. There is no revenue data.",
        ("bar", "expense_group", "amount_usd")),
    "heatmap": Answer("November Other OpEx heat-map flags", (HEATMAP,), f"""
        SELECT coalesce(classification,'Total') AS classification, count(*) AS flags
        FROM gold.{HEATMAP} GROUP BY GROUPING SETS ((), (classification)) ORDER BY flags DESC
    """, "Flags are as-reported vs budget at ≥$3,000 and ≥30% absolute variance. Classifications use supplied synthetic evidence."),
    "workflow": Answer("November mapping workflow match rate", (WORKFLOW,), f"""
        SELECT coalesce(item_type,'Total') AS item_type, count(*) AS items,
            count(*) FILTER (WHERE status='Proposed - needs review') AS needs_review,
            round(100.0 * count(*) FILTER (WHERE status LIKE 'Auto:%') / count(*),1) AS match_rate_pct
        FROM gold.{WORKFLOW} GROUP BY GROUPING SETS ((), (item_type)) ORDER BY items DESC
    """, "The review gate takes precedence over confidence alone; new RETRO codes require review."),
    "comp": Answer("November compensation workbook flags", (COMP,), f"""
        SELECT coalesce(region,'Total') AS region, count(*) AS agencies,
            count(*) FILTER (WHERE flag='Flag') AS agencies_flagged, sum(headcount_nov) AS headcount,
            round(sum(comp_mtd_actual),2) AS mtd_actual_usd, round(sum(comp_ytd_actual),2) AS ytd_actual_usd
        FROM gold.{COMP} GROUP BY GROUPING SETS ((), (region)) ORDER BY agencies DESC
    """, "Thresholds: ≥6% absolute YTD variance or ≥12% absolute MTD variance."),
    "bridge": Answer("Q3 compensation bridge with and without employee ID links", (BRIDGE, BRIDGE_DETAIL, BRIDGE_REFERENCE), f"""
        SELECT 'Portfolio (live)' AS scope, version, bucket, change AS change_usd FROM gold.{BRIDGE}
        UNION ALL SELECT 'Kendrick (live)', version, bucket, round(sum(change),2) FROM gold.{BRIDGE_DETAIL}
            WHERE agency_id='AG170' GROUP BY version,bucket
        UNION ALL SELECT 'Portfolio (full-link reference)', version, bucket, change FROM gold.{BRIDGE_REFERENCE}
            WHERE version='With employee ID crosswalk'
        ORDER BY scope,version,bucket
    """, "Q3 2026 versus Q3 2025. Paycor IDs can change at conversion. Live figures use only available links, including the Kendrick seed if uploaded. The supplied full-link reference is separate; the Kendrick file does not repair every agency."),
    "adobe": Answer("Bellamy Adobe reclassification", ("fact_adobe_reclass", "dim_account"), """
        SELECT period, from_gl, f.gl_name AS reported_account, to_gl, t.gl_name AS mapped_account,
            round(sum(amount),2) AS adobe_spend_usd
        FROM gold.fact_adobe_reclass a JOIN gold.dim_account f ON a.from_gl=f.gl_account
            JOIN gold.dim_account t ON a.to_gl=t.gl_account
        WHERE agency_id='AG159' AND period BETWEEN '2026-08' AND '2026-11'
        GROUP BY ALL ORDER BY period,from_gl
    """, "Vendor routing standardizes Adobe as Software under VR-001. Reclassification changes the account, not the amount of each bill."),
    "restatement": Answer("McAllister producer draws under current rules", ("fact_paycor_restatement", "dim_account"), """
        SELECT r.earnings_code, r.from_gl, f.gl_name AS reported_account, r.to_gl, t.gl_name AS restated_account,
            min(period) AS first_month, max(period) AS last_month, round(sum(amount),2) AS reclassified_usd
        FROM gold.fact_paycor_restatement r JOIN gold.dim_account f ON r.from_gl=f.gl_account
            JOIN gold.dim_account t ON r.to_gl=t.gl_account
        WHERE paycor_company='PCY1005' AND earnings_code='SAL2'
        GROUP BY ALL
    """, "SAL2 was reported as Salaries but is treated as producer draws by the approved mapping; DRAW is the replacement earnings code, not a new expense."),
}
INTENTS = [
    (("reclassifications rather than", "real spend", "real change vs"), "contrast"),
    (("mapped automatically", "automation rate", "automation target"), "automation"),
    (("prior-year", "prior year", "ownership-aware", "pro forma before"), "ownership"),
    (("bellamy", "adobe"), "adobe"), (("kendrick", "compensation bridge", "crosswalk"), "bridge"),
    (("heat map", "heatmap"), "heatmap"), (("workflow", "needs review", "unresolved"), "workflow"),
    (("compensation workbook", "agencies were flagged"), "comp"),
    (("mcallister", "sal2", "restat"), "restatement"), (("operating expense mix", "opex mix"), "mix"),
]

def workflow_summary(result: dict) -> str:
    for values in result.get("rows", []):
        row = dict(zip(result["columns"], values))
        if row.get("item_type") == "Total":
            reviewed = f"; {row['analyst_approved']:,} approved by an Analyst" if row.get("analyst_approved") else ""
            return (f"{row['items']:,} items: {row['match_rate_pct']:.1f}% matched an approved rule "
                    f"or a ≥90%-confidence proposal; {row['needs_review']:,} need review{reviewed}")
    return ""


@tool
async def query_abry_metric(metric: Literal["mix", "heatmap", "workflow", "comp", "bridge", "adobe", "restatement",
                                           "contrast", "automation", "ownership"]) -> dict:
    """Run a vetted ABRY metric: mix (last twelve months), heatmap (November flags), workflow
    (mapping match rate), comp (compensation workbook), bridge (Kendrick and portfolio Q3),
    adobe (Bellamy reclassification), restatement (McAllister draws), contrast (real spend versus reclassification),
    automation (November close against target), or ownership (prior-year actuals versus pro forma).
    """
    answer = QUERIES[metric]
    sql = answer.sql.strip()
    result = await mcp_tools.call("query", sql=sql)
    if metric in ("workflow", "automation") and (summary := workflow_summary(result)):
        result = {**result, "summary": summary}
    return {"title": answer.title, "note": answer.note, "sources": [f"gold.{t}" for t in answer.sources],
            "returned_row_count": len(result.get("rows", [])), **result, "sql": sql}
