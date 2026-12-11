"""Governed DuckDB queries for the insurance walkthrough."""

from dataclasses import dataclass
from typing import Literal

from langchain_core.tools import tool

from . import mcp_tools


@dataclass(frozen=True)
class Answer:
    title: str
    sources: tuple[str, ...]
    sql: str
    note: str = ""
    chart: tuple[str, str, str] | None = None


LAST_CLOSED = "2026-11"
L12M = f"BETWEEN '2025-12' AND '{LAST_CLOSED}'"
REVENUE = "fact_revenue_monthly"
AGENCY = "dim_agency"
EXPENSE = "fact_operating_expense_monthly"
RETENTION = "fact_client_retention_monthly"
LOSS = "fact_carrier_loss_ratio_annual"
BUDGET = "fact_budget_monthly"
FTE = "fact_headcount_monthly"

QUERIES = {
    "organic": Answer("Organic revenue growth by comparable agency cohort", (REVENUE, AGENCY), f"""
        WITH years(y) AS (VALUES (2024), (2025)), totals AS (
          SELECT y, COALESCE(line_of_business, 'Portfolio') AS business_line,
                 SUM(revenue) FILTER (WHERE LEFT(period, 4) = CAST(y AS VARCHAR)) AS current_revenue,
                 SUM(revenue) FILTER (WHERE LEFT(period, 4) = CAST(y-1 AS VARCHAR)) AS prior_revenue
          FROM years CROSS JOIN {REVENUE} JOIN {AGENCY} USING (agency_id)
          WHERE CAST(acquisition_date AS DATE) <= MAKE_DATE(y-1, 1, 1)
            AND LEFT(period, 4) IN (CAST(y AS VARCHAR), CAST(y-1 AS VARCHAR))
          GROUP BY GROUPING SETS ((y, line_of_business), (y))
        ), comparison AS (
          SELECT business_line, y,
                 ROUND(100*(current_revenue / NULLIF(prior_revenue, 0)-1), 2) AS growth
          FROM totals
        )
        SELECT business_line, MAX(growth) FILTER (WHERE y=2024) AS growth_2024_pct,
               MAX(growth) FILTER (WHERE y=2025) AS growth_2025_pct
        FROM comparison GROUP BY 1 ORDER BY business_line <> 'Portfolio', business_line
    """, "Each year compares agencies owned from the start of both periods. "
         "The LOB breakdown shows where growth changed; the extracts do not isolate rate from volume or mix."),
    "retention": Answer("2024 personal-lines policy retention by region", (RETENTION, AGENCY), f"""
        SELECT region, ROUND(100.0*SUM(renewed_policies)/NULLIF(SUM(renewal_eligible_policies), 0), 2) AS retention_pct
        FROM {RETENTION} JOIN {AGENCY} USING (agency_id)
        WHERE period BETWEEN '2024-01' AND '2024-12' AND line_of_business='Personal Lines'
        GROUP BY 1 ORDER BY 2, 1
    """, "Retention is renewed policies divided by eligible policies.",
        ("bar", "region", "retention_pct")),
    "contingent": Answer("Southeast contingent commissions vs. prior-year carrier loss ratios",
        (REVENUE, LOSS, AGENCY), f"""
        WITH commissions AS (
          SELECT CAST(LEFT(period, 4) AS INTEGER) AS payment_year, SUM(revenue) AS income
          FROM {REVENUE} JOIN {AGENCY} USING (agency_id)
          WHERE region='Southeast' AND revenue_type='Contingent Commission'
            AND period BETWEEN '2024-01' AND '2025-12' GROUP BY 1
        ), ratios AS (
          SELECT year + 1 AS payment_year,
                 100*SUM(loss_ratio*written_premium)/NULLIF(SUM(written_premium), 0) AS loss_pct
          FROM {LOSS} JOIN {AGENCY} USING (agency_id)
          WHERE region='Southeast' AND year IN (2023, 2024) GROUP BY 1
        )
        SELECT payment_year, ROUND(COALESCE(income, 0), 2) AS contingent_usd,
               ROUND(loss_pct, 2) AS prior_year_weighted_loss_pct
        FROM ratios LEFT JOIN commissions USING (payment_year) ORDER BY 1
    """, "Prior-year loss experience is compared with following-year profit sharing. "
         "The synthetic scenario models higher 2024 losses reducing 2025 payouts.",
        ("bar", "payment_year", "contingent_usd")),
    "deal": Answer("2022–24 acquisitions below their Year 2 revenue model", (REVENUE, AGENCY), f"""
        WITH actual AS (
          SELECT agency_id, agency_name, deal_model_y2_revenue, SUM(revenue) AS revenue
          FROM {REVENUE} JOIN {AGENCY} USING (agency_id)
          WHERE YEAR(CAST(acquisition_date AS DATE)) BETWEEN 2022 AND 2024
            AND DATE_DIFF('month', CAST(acquisition_date AS DATE), DATE '{LAST_CLOSED}-01') >= 23
            AND DATE_DIFF('month', CAST(acquisition_date AS DATE), CAST(period || '-01' AS DATE)) BETWEEN 12 AND 23
          GROUP BY 1, 2, 3
        )
        SELECT agency_name, ROUND(revenue, 2) AS actual_usd, ROUND(deal_model_y2_revenue, 2) AS model_usd,
               ROUND(100*revenue/deal_model_y2_revenue, 2) AS pct_of_model
        FROM actual WHERE deal_model_y2_revenue > 0 AND revenue < deal_model_y2_revenue
        ORDER BY pct_of_model, agency_name
    """, "Year 2 is months 12–23 after the acquisition month. Only completed Year 2 windows are compared."),
    "captive": Answer("Adjusted EBITDA margin for the captive-conversion cohort", (REVENUE, EXPENSE, AGENCY), f"""
        WITH r AS (
          SELECT LEFT(period, 4) AS reporting_year, SUM(revenue) AS revenue
          FROM {REVENUE} JOIN {AGENCY} USING (agency_id)
          WHERE agency_profile='Captive conversion' AND period <= '{LAST_CLOSED}' GROUP BY 1
        ), e AS (
          SELECT LEFT(period, 4) AS reporting_year, SUM(amount) AS expense
          FROM {EXPENSE} JOIN {AGENCY} USING (agency_id)
          WHERE agency_profile='Captive conversion' AND expense_class='Operating'
            AND period <= '{LAST_CLOSED}' GROUP BY 1
        )
        SELECT reporting_year, ROUND(100*(revenue-expense)/NULLIF(revenue, 0), 2) AS margin_pct
        FROM r JOIN e USING (reporting_year) ORDER BY 1
    """, "Cohort margin uses agency operating expenses without allocating HQ. 2021 starts at the cohort's "
         "December acquisition; 2026 is through November.", ("line", "reporting_year", "margin_pct")),
    "budget": Answer("2026 YTD actual vs. budget by region · through November", (REVENUE, BUDGET, AGENCY), f"""
        WITH r AS (
          SELECT period, agency_id, SUM(revenue) AS revenue FROM {REVENUE}
          WHERE period BETWEEN '2026-01' AND '{LAST_CLOSED}' GROUP BY 1, 2
        )
        SELECT COALESCE(region, 'Portfolio') AS region, ROUND(SUM(COALESCE(revenue, 0)), 2) AS actual_usd,
               ROUND(SUM(budget_revenue), 2) AS budget_usd,
               ROUND(100*(SUM(COALESCE(revenue, 0))/NULLIF(SUM(budget_revenue), 0)-1), 2) AS variance_pct
        FROM {BUDGET} LEFT JOIN r USING (period, agency_id) JOIN {AGENCY} USING (agency_id)
        WHERE period BETWEEN '2026-01' AND '{LAST_CLOSED}'
        GROUP BY GROUPING SETS ((region), ())
        ORDER BY GROUPING(region) DESC, variance_pct
    """, "Compares actuals for budgeted agency-months; negative variance means behind plan."),
    "carrier": Answer("Top five carriers by trailing 12-month revenue share", (REVENUE, "dim_carrier"), f"""
        WITH r AS (
          SELECT carrier_id, SUM(revenue) AS revenue FROM {REVENUE}
          WHERE period {L12M} AND carrier_id IS NOT NULL GROUP BY 1
        ), ranked AS (
          SELECT carrier_name, revenue, 100*revenue/NULLIF(SUM(revenue) OVER (), 0) AS share
          FROM r JOIN dim_carrier USING (carrier_id) ORDER BY revenue DESC, carrier_name LIMIT 5
        )
        SELECT carrier_name, ROUND(revenue, 2) AS revenue_usd, ROUND(share, 2) AS share_pct,
               ROUND(SUM(share) OVER (), 2) AS top_five_share_pct
        FROM ranked ORDER BY revenue DESC, carrier_name
    """, "Shares use revenue attributed to a named carrier from December 2025 through November 2026.",
        ("bar", "carrier_name", "share_pct")),
    "fte": Answer("Trailing 12-month revenue per average FTE by region", (REVENUE, FTE, AGENCY), f"""
        WITH r AS (
          SELECT agency_id, SUM(revenue) AS revenue FROM {REVENUE} WHERE period {L12M} GROUP BY 1
        ), h AS (
          SELECT agency_id, SUM(total_fte)/12.0 AS fte FROM {FTE} WHERE period {L12M} GROUP BY 1
        )
        SELECT region, ROUND(SUM(revenue)/NULLIF(SUM(fte), 0), 2) AS revenue_per_fte_usd
        FROM r JOIN h USING (agency_id) JOIN {AGENCY} USING (agency_id)
        GROUP BY 1 ORDER BY 2 DESC, 1
    """, "December 2025 through November 2026. Regional revenue divided by regional average monthly FTE.",
        ("bar", "region", "revenue_per_fte_usd")),
    "rank": Answer("Top 15 agencies by adjusted EBITDA margin, with revenue growth", (REVENUE, EXPENSE, AGENCY), f"""
        WITH r AS (
          SELECT agency_id, SUM(revenue) FILTER (WHERE period {L12M}) AS revenue,
                 SUM(revenue) FILTER (WHERE period BETWEEN '2024-12' AND '2025-11') AS prior
          FROM {REVENUE} WHERE period BETWEEN '2024-12' AND '{LAST_CLOSED}' GROUP BY 1
        ), e AS (
          SELECT agency_id, SUM(amount) AS expense FROM {EXPENSE}
          WHERE period {L12M} AND expense_class='Operating' GROUP BY 1
        )
        SELECT agency_name, region, ROUND(100*(revenue-expense)/NULLIF(revenue, 0), 2) AS margin_pct,
               ROUND(100*(revenue/NULLIF(prior, 0)-1), 2) AS growth_pct
        FROM r JOIN e USING (agency_id) JOIN {AGENCY} USING (agency_id)
        WHERE CAST(acquisition_date AS DATE) <= DATE '2024-12-01' AND revenue > 0 AND prior > 0
        ORDER BY margin_pct DESC, growth_pct DESC, agency_name LIMIT 15
    """, "Compares the 12 months ended November 2026 against the previous 12 months for agencies owned "
         "throughout both periods; margin excludes any allocation of HQ.",
        ("bar", "agency_name", "margin_pct")),
    "migration": Answer("Technology spend before and after Applied Epic migration", (EXPENSE, AGENCY), f"""
        WITH monthly AS (
          SELECT agency_id, DATE_DIFF('month', CAST(ams_migration_date AS DATE),
                 CAST(period || '-01' AS DATE)) AS m, amount
          FROM {EXPENSE} JOIN {AGENCY} USING (agency_id)
          WHERE pl_line='Technology & Software' AND period <= '{LAST_CLOSED}'
            AND current_ams='Applied Epic'
            AND CAST(ams_migration_date AS DATE) >= CAST(acquisition_date AS DATE) + INTERVAL 12 MONTH
        ), paired AS (
          SELECT agency_id, SUM(amount) FILTER (WHERE m BETWEEN -12 AND -1) AS before,
                 SUM(amount) FILTER (WHERE m BETWEEN 0 AND 11) AS after
          FROM monthly GROUP BY 1 HAVING COUNT(DISTINCT m) FILTER (WHERE m BETWEEN -12 AND -1)=12
                                    AND COUNT(DISTINCT m) FILTER (WHERE m BETWEEN 0 AND 11)=12
        )
        SELECT COUNT(*) AS agencies, ROUND(SUM(before), 2) AS before_usd,
               ROUND(SUM(after), 2) AS after_usd,
               ROUND(100*(SUM(after)/NULLIF(SUM(before), 0)-1), 2) AS change_pct
        FROM paired
    """, "Uses complete 12-month windows before and starting at migration. This is a comparison, not a causal estimate."),
}

INTENTS = [
    (("organic growth",), "organic"),
    (("retention",), "retention"),
    (("contingent income", "contingent commission", "profit sharing"), "contingent"),
    (("deal model", "year 2 model", "earn-out"), "deal"),
    (("captive conversion", "captive-conversion"), "captive"),
    (("budget",), "budget"),
    (("carrier concentration", "top carriers", "top 5 carriers", "top five carriers", "concentrated"), "carrier"),
    (("per fte",), "fte"),
    (("rank agencies", "league table"), "rank"),
    (("migrated", "migration", "technology spend"), "migration"),
]


@tool
async def query_insurance_metric(metric: Literal["organic", "retention", "contingent", "deal", "captive",
                                                  "budget", "carrier", "fte", "rank", "migration"]) -> dict:
    """Run the governed insurance metric against live gold data. Use this for the standard walkthrough:
    organic = comparable-cohort growth in 2024 and 2025; retention = 2024 personal-lines retention by region;
    contingent = Southeast 2024–25 contingent income and the prior-year loss ratios;
    deal = 2022–24 acquisitions below their completed Year 2 model; captive = captive conversion EBITDA trend;
    budget = November 2026 YTD actual vs. budget by region; carrier = top five carriers and trailing concentration;
    fte = trailing revenue per average FTE by region; rank = top agencies by trailing margin and revenue growth;
    migration = paired agency technology spending before and after Applied Epic migration.
    For a different period, region or metric definition, use the ordinary SQL tools instead.
    """
    answer = QUERIES[metric]
    sql = answer.sql.strip()
    result = await mcp_tools.call("query", sql=sql)
    return {"title": answer.title, "note": answer.note, "sources": [f"gold.{table}" for table in answer.sources],
            "returned_row_count": len(result.get("rows", [])), **result, "sql": sql}
