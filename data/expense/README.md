# Expense mapping demo dataset (synthetic)

**All data is synthetic.** Branch names, people, vendors and figures are invented. The scale is calibrated to the call with Nick: about 250 acquired insurance-brokerage branches, revenue just under $1B (about $960M over the last 12 months), 60% of branches on the group ERP and 40% sending monthly trial balances, and about 11% of expenses that can only be mapped at summary level. Regenerate with `python3 gen_expense.py` (seed 7).

Period: Jan 2024 – Nov 2026, monthly (three years of history, as in the brief). Currency: USD.

## The scenario

| How a branch reports | Branches | What lands in Databricks |
|---|---|---|
| **ERP integrated** | 150 | ERP journal lines with vendor detail, after the branch's cutover. For months **before** cutover, the conversion carried over only **one summary line per account**, so that detail was lost. |
| **Trial balance + central payroll** | 66 | A monthly **year-to-date trial balance** on the branch's own chart of accounts, plus employee-level pay from the consolidated payroll system. |
| **Trial balance + own payroll** | 34 | Trial balance only. Compensation comes from the trial balance at summary level. |
| Corporate HQ | 1 | ERP and payroll. |

So most compensation, the biggest cost, has detail everywhere through the payroll register. The G&A of trial-balance branches, and all costs of own-payroll branches, are **summary only**. That is about 11% of the last 12 months' expenses, matching Nick's estimate that about 12% "can't be mapped".

## Folders

### `raw/` — what the sources give you
- `erp/erp_gl_journal_lines.csv` (207k lines). Columns: entity, account (consolidated chart), signed amount (revenue is a credit, so negative), source, vendor and vendor category.
  - Sources: `AP`, `PAYROLL` journals, `AMS-INTERFACE` revenue and `CONVERSION_SUMMARY` (pre-cutover summary lines).
- `trial_balances/tb_monthly_submissions_ytd.csv` (46k rows). Columns: submitter code, local account and name, **YTD** debit and credit.
  - Monthly activity = this month's YTD balance − last month's, within the same year.
  - Four local chart templates: QuickBooks-style, Sage-style, Xero-style and a coarse legacy chart.
- `payroll/payroll_register.csv` (128k rows). One row per employee per month: base, commission, bonus, employer taxes, health, retirement. Job titles vary by branch.
- `known_data_issues.csv`: every planted issue, with counts.

### `mapping/` — the logic that lives in Excel today
- `branch_master.csv`: the branch identity across systems (ERP entity, TB submitter code, payroll company code), integration status, cutover month and local chart template.
- `consolidated_chart_of_accounts.csv`: the group chart, with its P&L reporting lines.
- `local_coa_mapping.csv`: local account → consolidated account. It includes:
  - **Direct** rules (one-to-one).
  - **Allocation** rules: coarse local accounts split by FP&A-approved shares.
  - **Branch overrides**: five branches use an account differently.
  - **Versioned rules** with effective dates, for example Xero "Subcontractors" remapped from temp labour to IT support from Jan 2025, with history restated.
- `payroll_mapping.csv`: role × earnings type → account, versioned. Producer bonuses moved from *Bonuses – Staff* to *Producer Commissions & Bonuses* from Jan 2025. This is the "one year commissions go here, now there" example.
- `job_title_mapping.csv`: about 20 job-title variants mapped to 6 roles.
- `vendor_category_rules.csv`: transaction rules, for example software invoices coded to Other G&A are reclassified to Software.

### `gold/` — produced by applying `mapping/` to `raw/` (the pipeline is in `gen_expense.py`)
| Table | Grain | Notes |
|---|---|---|
| `fact_pnl_mapped_monthly` | month × branch × account × source × rule | Revenue and expenses as positive amounts. `detail_level` is Transaction detail or Summary only; `mapping_rule_id` gives lineage to the rule used; `review_required` flags suspense and estimates. Compensation comes from the payroll register wherever it exists (system of record); ledger compensation is used for reconciliation. |
| `fact_mapping_exceptions` | exception | Unmapped local accounts (suspense, with suggested mapping and confidence), auto-reclassified invoices, payroll vs ledger breaks above 3%, and late trial balances. |
| `fact_reconciliation_monthly` | month × branch | Ledger compensation vs payroll register. |
| `fact_payroll_drivers_monthly` | month × branch × role | Headcount, pay components and benefit enrolment: the cost drivers. |
| `fact_ap_spend_by_vendor_monthly` | month × branch × account × vendor | G&A detail for ERP branches. |
| `dim_branch`, `dim_account`, `dim_date` | | |

## Planted issues (for the pipeline and exception demo)
- **Conversion summaries:** branches that cut over in 2024–26 have no transaction detail before cutover.
- **YTD trial balances:** these must be differenced into monthly activity, and sign conventions differ by source.
- **Coarse local accounts:** for example "Office Expense" or "Operating Expenses" need allocation rules.
- **New local accounts:** from Sep 2025, eight branches use accounts that aren't in the mapping (6455 *IT Consulting*, 62100 *Cyber Insurance*, 466 *Cloud Hosting*). They go to suspense as open exceptions with a suggested mapping.
- **Miscoded invoices:** about 300 software invoices coded to Other G&A, auto-reclassified by rule VR-001, with an audit trail.
- **Late trial balances:** three branches haven't sent their Nov 2026 trial balance. It's estimated from October and flagged.
- **Reconciliation breaks:** 65 branch-months where ledger compensation and the payroll register differ by more than 3% (6 still open).
- **Versioned remaps:** two remaps that restate history (producer bonuses, Xero subcontractors).

## Cost-driver storylines (what natural-language questions should surface)
- Operating expenses **+16.0%** vs revenue **+15.4%**, so adjusted EBITDA margin falls from about 27.3% to **26.9%**.
- **About two-thirds** of the cost increase comes from **acquired branches**. Same-store growth is mostly salaries/headcount, benefits and producer pay.
- **Health cost per enrolled employee rises about 9–10% a year**, against about 3.5% for base salary.
- **Producer compensation** moves with revenue: about 19% of commission revenue.
- **Occupancy is flat same-store:** office consolidations at 14 branches from Jul 2025 offset 3% rent escalators. There's a one-off lease exit cost in Jun 2025.
- **Technology:** duplicate legacy-AMS licences around each ERP cutover.
- **Accounting fees:** trial-balance branches pay outside bookkeepers, so their accounting fees are about twice those of ERP branches.

## Suggested demo questions
- "Why did operating expenses grow faster than revenue in the last 12 months?"
- "Split the cost increase between acquired branches and same-store."
- "How has health cost per employee changed since 2024?"
- "Which branches have expenses we can't explain below the trial balance, and how much?"
- "Show open mapping exceptions and the suggested fix."
- "What would the 2024 P&L look like under today's mapping rules?" (restatement)
