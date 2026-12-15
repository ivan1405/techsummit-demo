# Highstreet expense-mapping demo dataset, v2 (synthetic)

**All data is synthetic.** Agencies, people, vendors, earnings codes and amounts are invented. The structure follows Nick's expense-mapping brief of 14 Dec 2026: the source systems, the mapping problems and the outputs it asks for. Treat the brief itself as highly confidential; this dataset contains none of its non-public figures. Regenerate with `python3 gen_v2.py` then `python3 gold_v2.py`.

Period: Jan 2024 – Nov 2026, monthly (35 months, inside the brief's 24–36). Nov 2026 is the "current month" for the monthly workflow and heat map. Expenses only; no revenue data is included.

## Scale at a glance
| Item | Figure |
|---|---|
| Agencies (legal entities, one Paycor company each) | 250 |
| Branches (offices) | 382 |
| Employees paid in Nov 2026 | 3,649 |
| Distinct Paycor earnings codes | about 2,050 (around 8 per company, all different) |
| Operating expense, last 12 months | $611M: compensation $511M (84%), Other OpEx $98M, non-recurring $3M |
| NetSuite transaction detail vs trial-balance totals | **59% / 41%** of operating expense, in line with the brief's 60/40 |
| Detail once Paycor is used for pay | **93%** of operating expense |

## How it maps to the brief
| Brief | Where it is in the dataset |
|---|---|
| §3 NetSuite OneWorld GL | `raw/netsuite/gl_transaction_lines.csv`. Sources: `TIPALTI`, `CONCUR`, `PAYCOR_JE` and `MANUAL_JE` for integrated agencies; `TB_IMPORT` for trial-balance agencies; `PRO_FORMA` for history booked at acquisition |
| §3 Tipalti | `raw/tipalti/bill_lines.csv`, with vendor and line description |
| §3 SAP Concur | `raw/concur/expense_lines.csv`, with expense type |
| §3 Paycor, one setup per EIN | `raw/paycor/earnings_detail.csv` (company, employee ID, department code, title, earnings code, amount) and `raw/paycor/employees.csv` |
| §3 Trial balances, layouts change | `raw/trial_balances/<YYYY-MM>/<agency>_<YYYYMM>.csv`, 3,360 files in four layouts; about 18% differ from the agency's usual layout |
| §3 NetSuite Planning budget | `raw/netsuite/planning_budget.csv` (subsidiary × GL × month, 2025–26) |
| §4 Per-entity chart mappings | `mapping/current/entity_coa_mapping.csv`: today's tables, inconsistent across entities |
| §4 Earnings codes | `mapping/current/paycor_earnings_code_mapping.csv`: today's mapping, with errors and gaps |
| §4 Departments, people, hierarchy | `mapping/reference/department_codes.csv` (SVC split in Jul 2025), `branch_region_hierarchy.csv` (region split in Jan 2025), `employee_id_crosswalk.csv` (partial) |
| §4 Pro forma history | `PRO_FORMA` lines for the 24 months before each acquisition inside the window |
| §6A History: taxonomies, mapping tables, change log, exceptions | `mapping/reference/standard_expense_taxonomy.csv`, `earnings_taxonomy.csv`; `gold/mapping_approved/*`; `gold/mapping_change_log.csv`; `gold/history_mapping_exceptions.csv` |
| §6B Monthly workflow | `gold/fact_mapping_workflow_2026_11.csv`: every November item, matched by rule or proposed, with confidence and evidence |
| §6C Outputs | `gold/fact_expense_mapped_monthly.csv`, `fact_opex_heatmap_flags_2026_11.csv`, `fact_comp_workbook_2026_11.csv`, `fact_comp_bridge_q3_2026_*.csv` |
| Reconciliation | `gold/fact_reconciliation_monthly.csv`: mapped totals vs NetSuite as reported, every agency-month within 2% |

## Planted mapping problems (from §4)
- **Vendors coded inconsistently:**
  - Adobe goes to Supplies at 30 agencies; 8 of them were recoded to Software in Nov 2026.
  - Zoom goes to Other Software at 35 agencies.
  - Amazon Business is coded at random between IT and Supplies whatever the item.
  - Software subscriptions are expensed through Concur as T&E.
- **Earnings codes:**
  - Draws are coded `SAL2 Salary - Producer` and commissions `BONC Bonus - Commission` at some agencies.
  - About 60% of those agencies corrected the code from Jul 2025, going forward only, so their history differs.
  - `SPOT` awards from Apr 2026 aren't in today's mapping, and `RETRO` pay is new in Nov 2026.
- **Departments and IDs:**
  - SVC was retired in Jul 2025, but 50 agencies still post to it.
  - Employee IDs change from legacy format to `HS…` when an agency converts; the crosswalk is missing for about 15% of converted agencies.
- **Trial balances:**
  - Combined local accounts, such as "Office Expense", which each entity maps to a different single GL today.
  - New local accounts appear from Sep 2025.
  - Six entities' import mapping changed in Nov 2026.
  - Four file layouts: YTD debit/credit; a header block with signed YTD balance; monthly activity plus YTD; and semicolon-separated text with $ and parentheses.
- **Budget timing:** the E&O premium is billed annually in November at 12 agencies; the budget spreads it monthly.

## Outputs and headline results
- **Other OpEx heat map, Nov 2026** (as reported vs budget, |variance| ≥ $3K and ≥ 30%): **93 flags**, close to the brief's ~100.
  - 27 are reclassifications, not changes in spend.
  - 13 are real changes, 12 are timing, and 41 need review.
  - Each flag carries first-draft commentary. Trial-balance agencies always go to review, because there is no detail behind them.
- **Monthly workflow, Nov 2026:** 6,569 items. **98.6% matched an approved rule or a ≥90%-confidence proposal; 94 go to review** (76 department codes, 12 new vendors, 4 new earnings codes, and the low-confidence ones).
- **Compensation workbook:** agency and region view, month to date and year to date vs budget; 68 agencies flagged (≥6% YTD or ≥12% MTD).
- **Quarterly compensation bridge, Q3 2026 vs Q3 2025, by person:** +$14.9M.
  - Hires +$13.8M, terminations −$13.1M, acquisitions +$7.2M.
  - Commissions and draws +$3.6M, merit +$2.2M, benefits and taxes +$1.4M.
  - Cost initiatives −$0.3M (16 positions eliminated in Oct 2025).
  - **Without the employee ID crosswalk,** hires and terminations each roughly double to ±$28M, because converted employees look like leavers and new joiners.
- **Change log:** 1,048 changes, each with rule, from/to, effective date, whether history is restated, approver role and date.

## Suggested demo thread
- **Trial-balance layouts:** *Newcomb-Olsen Insurance Services* (AG082, files `NEWCOM-082_*`) uses all four layouts during the period.
- **Earnings codes:** *McAllister Benefits Group* (Paycor PCY1005) coded draws as `SAL2 Salary - Producer` until Jun 2025 and `DRAW` after. Today's mapping puts the old code in Salaries.
- **Reclassification:** *Bellamy Family Insurance* (SUB-259) shows Adobe moving from Supplies to Other Software in Nov 2026. The heat map flags it, and the mapped view shows no change in spend.
- **Missing crosswalk:** *Kendrick Insurance Agency* (PCY1170, converted Jun 2026) has no crosswalk, so in the raw bridge its whole team appears as leavers in Q3 2025 and new joiners in Q3 2026.
