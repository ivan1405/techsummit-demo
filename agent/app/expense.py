"""Vetted live SQL for the expense-mapping walkthrough."""

from typing import Literal

from langchain_core.tools import tool

from . import mcp_tools
from .insurance import Answer

PNL, ACCOUNT, BRANCH = "fact_pnl_mapped_monthly", "dim_account", "dim_branch"
DRIVERS, EXCEPTIONS = "fact_payroll_drivers_monthly", "fact_mapping_exceptions"
WINDOW = """WITH x AS (
 SELECT p.*, a.pl_group, a.pl_line, a.in_adjusted_ebitda, b.erp_integrated, b.central_payroll, b.branch_name,
 (p.branch_code='HQ' OR CAST(b.acquisition_date AS DATE)<=DATE '2024-12-01') AS same_store,
 (a.pl_group NOT IN ('Revenue','Suspense') AND a.in_adjusted_ebitda) AS opex,
 CASE WHEN period BETWEEN '2025-12' AND '2026-11' THEN 'Latest' ELSE 'Prior' END AS reporting_window
 FROM gold.fact_pnl_mapped_monthly p JOIN gold.dim_account a USING(account) JOIN gold.dim_branch b USING(branch_code)
 WHERE period BETWEEN '2024-12' AND '2026-11'
) """
QUERIES = {
    "growth": Answer("Why operating expenses grew faster than revenue", (PNL, ACCOUNT, BRANCH), WINDOW + """
    , totals AS (
      SELECT coalesce(pl_line,'Adjusted operating expenses') AS measure,
      SUM(amount) FILTER (WHERE reporting_window='Prior') AS prior,
      SUM(amount) FILTER (WHERE reporting_window='Latest') AS latest
      FROM x WHERE opex GROUP BY GROUPING SETS ((pl_line),())
      UNION ALL SELECT 'Revenue', SUM(amount) FILTER (WHERE reporting_window='Prior'), SUM(amount) FILTER (WHERE reporting_window='Latest')
      FROM x WHERE pl_group='Revenue'
    )
    SELECT measure, ROUND(prior,2) prior_usd, ROUND(latest,2) latest_usd, ROUND(latest-prior,2) increase_usd,
    ROUND(100*(latest/NULLIF(prior,0)-1),2) growth_pct FROM totals
    UNION ALL SELECT 'Adjusted EBITDA margin (%)', ROUND(100*(1-o.prior/r.prior),2),
       ROUND(100*(1-o.latest/r.latest),2), ROUND(100*(o.prior/r.prior-o.latest/r.latest),2), NULL
    FROM totals o CROSS JOIN totals r WHERE o.measure='Adjusted operating expenses' AND r.measure='Revenue'
    ORDER BY 4 DESC
    """, "Latest Dec 2025–Nov 2026 vs. prior Dec 2024–Nov 2025. Adjusted opex includes HQ and excludes suspense/non-recurring. The change is descriptive, not causal."),
    "bridge": Answer("Expense increase: acquired branches vs. same-store", (PNL, ACCOUNT, BRANCH), WINDOW + """
    , changes AS (SELECT CASE WHEN same_store THEN 'Same-store incl. HQ' ELSE 'Acquired' END AS cohort,
      COALESCE(pl_line,'Total') AS line, SUM(CASE WHEN reporting_window='Latest' THEN amount ELSE -amount END) AS delta
      FROM x WHERE opex GROUP BY GROUPING SETS ((same_store),(same_store,pl_line)))
    SELECT cohort, line, ROUND(delta,2) increase_usd,
      ROUND(100*delta/SUM(delta) FILTER(WHERE line='Total') OVER (),2) AS share_of_total_increase_pct
    FROM changes ORDER BY (line='Total') DESC, delta DESC
    """, "Same-store requires ownership by December 1, 2024 and includes HQ. Acquired measures the change for the remaining cohort, not their current expense total."),
    "health": Answer("Health cost per enrolled employee since 2024", (DRIVERS,), """
    SELECT LEFT(period,4) AS year, ROUND(12*SUM(health_benefits)/SUM(benefits_enrolled),2) AS annualized_health_per_enrolled,
      ROUND(12*SUM(health_benefits)/SUM(headcount),2) AS annualized_health_per_employee,
      ROUND(12*SUM(base_pay)/SUM(headcount),2) AS annualized_base_per_employee
    FROM gold.fact_payroll_drivers_monthly WHERE RIGHT(period,2)<='11' GROUP BY 1 ORDER BY 1
    """, "Comparable January–November periods annualized using employee-months; central payroll only, including HQ.",
        ("line", "year", "annualized_health_per_enrolled")),
    "coverage": Answer("Which branches have expenses with only summary detail?", (PNL, ACCOUNT, BRANCH), WINDOW + """
    SELECT CASE WHEN branch_code='HQ' THEN 'HQ' WHEN erp_integrated THEN 'ERP integrated'
       WHEN central_payroll THEN 'TB + central payroll' ELSE 'TB + own payroll' END AS reporting,
      count(DISTINCT branch_code) branches, ROUND(SUM(amount),2) expense_usd,
      ROUND(COALESCE(SUM(amount) FILTER(WHERE detail_level='Summary only'),0),2) summary_usd,
      ROUND(100*COALESCE(SUM(amount) FILTER(WHERE detail_level='Summary only'),0)/SUM(amount),2) summary_pct
    FROM x WHERE reporting_window='Latest' AND pl_group NOT IN ('Revenue','Suspense')
    GROUP BY GROUPING SETS ((),(reporting))
    UNION ALL
    SELECT branch_code || ' ' || max(branch_name), 1, NULL, ROUND(SUM(amount),2), NULL
    FROM x WHERE reporting_window='Latest' AND NOT erp_integrated AND detail_level='Summary only'
      AND pl_group NOT IN ('Revenue','Suspense') GROUP BY branch_code
    ORDER BY branches DESC, summary_usd DESC LIMIT 15
    """, "All non-revenue, non-suspense expense, including non-recurring. Summary-only detail includes TB submissions, estimates and pre-cutover ERP conversions; it does not mean unmapped."),
    "branches": Answer("Trial-balance expense detail gaps by branch", (PNL, ACCOUNT, BRANCH), WINDOW + """
    SELECT branch_code, branch_name, ROUND(SUM(amount),2) summary_usd
    FROM x WHERE reporting_window='Latest' AND NOT erp_integrated AND detail_level='Summary only'
      AND pl_group NOT IN ('Revenue','Suspense') GROUP BY 1,2 ORDER BY 3 DESC LIMIT 15
    """, "Top 15 branches by expense for which no underlying transactions were delivered."),
    "exceptions": Answer("Open exceptions and suggested fixes", (EXCEPTIONS,), """
    SELECT issue, local_account, MAX(local_account_name) AS local_account_name, COUNT(*) AS records,
      COUNT(DISTINCT branch_code) AS branches, ROUND(SUM(ABS(amount)),2) gross_usd, suggested_account AS suggested_fix,
      MAX(confidence) AS dataset_confidence FROM gold.fact_mapping_exceptions WHERE status='Open'
    GROUP BY issue, local_account, suggested_account ORDER BY records DESC
    """, "Suspense suggestions are not applied automatically. Reconciliation and late-delivery items are separate from unsolved account mappings."),
    "restatement": Answer("2024 P&L under current mapping rules", ("fact_pnl_restatement_2024", ACCOUNT), """
    SELECT r.account AS account_code, a.account_name, a.pl_line, ROUND(r.as_reported,2) AS as_reported_usd,
      ROUND(r.restated,2) AS current_rules_usd, ROUND(r.restated-r.as_reported,2) AS change_usd
    FROM gold.fact_pnl_restatement_2024 r JOIN gold.dim_account a USING(account)
    ORDER BY ABS(change_usd) DESC, account_code
    """, "Compares effective-dated 2024 rules with current rules by account. Negative changes are amounts reclassified out of an account and positive changes are amounts reclassified in. This is not new spending; delivered Gold already restates payroll but uses historical TB rules."),
    "drivers": Answer("Expense drivers and denominator checks", (PNL, ACCOUNT, BRANCH), WINDOW + """
    SELECT reporting_window,
      ROUND(100*SUM(amount) FILTER(WHERE account='5000')/SUM(amount) FILTER(WHERE pl_group='Revenue'),2) producer_pct_all_revenue,
      ROUND(100*SUM(amount) FILTER(WHERE account='5000')/SUM(amount) FILTER(WHERE account IN ('4000','4010')),2) producer_pct_base_commission,
      ROUND(SUM(amount) FILTER(WHERE pl_line='Occupancy' AND same_store),2) same_store_occupancy,
      ROUND(SUM(amount) FILTER(WHERE account='6410' AND NOT erp_integrated)/COUNT(DISTINCT branch_code) FILTER(WHERE NOT erp_integrated),2) tb_accounting_per_branch,
      ROUND(SUM(amount) FILTER(WHERE account='6410' AND erp_integrated AND branch_code<>'HQ')/COUNT(DISTINCT branch_code) FILTER(WHERE erp_integrated AND branch_code<>'HQ'),2) erp_accounting_per_branch
    FROM x GROUP BY 1 ORDER BY 1
    """, "Producer pay excludes base salaries and is shown against two different revenue denominators. Account 6410 is an allocated reporting line for some trial balances; comparison is not proof of vendor spend."),
    "technology": Answer("Legacy AMS invoices near ERP cutovers", ("fact_ap_spend_by_vendor_monthly", BRANCH), """
    SELECT CASE WHEN DATE_DIFF('month',TRY_CAST(b.erp_cutover_month||'-01' AS DATE),CAST(p.period||'-01' AS DATE))
       BETWEEN -6 AND 2 THEN 'Six months before to two months after' ELSE 'Outside cutover window' END AS timing,
       COUNT(*) AS vendor_month_rows, COUNT(DISTINCT branch_code) AS branches, ROUND(SUM(amount),2) amount_usd
    FROM gold.fact_ap_spend_by_vendor_monthly p JOIN gold.dim_branch b USING(branch_code)
    WHERE vendor='Legacy AMS Vendor' GROUP BY 1 ORDER BY 1
    """, "Vendor labels are a proxy. They occur outside the cutover window too; they do not identify incremental duplicate-licence cost by themselves."),
}
INTENTS = [
    (("expense increase between", "cost increase", "same-store"), "bridge"),
    (("health cost", "health benefits per", "base salary per"), "health"),
    (("can't explain", "cannot explain", "below the trial balance", "summary-only", "summary only", "mapping coverage"), "coverage"),
    (("detail gaps by branch", "largest trial-balance"), "branches"),
    (("open mapping exceptions", "suggested fix", "mappings are unresolved"), "exceptions"),
    (("2024 p&l", "restat"), "restatement"),
    (("producer compensation", "occupancy", "accounting fees"), "drivers"),
    (("technology", "licences", "licenses", "cutover"), "technology"),
    (("expenses grow", "expense growth", "operating expense", "ebitda margin"), "growth"),
]


@tool
async def query_expense_metric(metric: Literal["growth","bridge","health","coverage","branches","exceptions",
                                               "restatement","drivers","technology"]) -> dict:
    """Run a vetted expense metric from live Gold data. Choose growth (opex vs revenue and margin), bridge
    (same-store vs acquired), health (cost per enrolled and per employee), coverage (summary detail by reporting
    type), branches (largest TB detail gaps), exceptions (open issues and suggested fixes), restatement (2024 by account code),
    drivers (producer pay, occupancy and accounting fees), or technology (legacy vendor spend near ERP cutover).
    """
    answer = QUERIES[metric]
    result = await mcp_tools.call("query", sql=answer.sql.strip())
    return {"title": answer.title, "note": answer.note, "sources": [f"gold.{table}" for table in answer.sources],
            "returned_row_count": len(result.get("rows", [])),
            **result, "sql": answer.sql.strip()}
