# Highstreet-style brokerage roll-up: synthetic demo dataset

**All data is synthetic.** Agency names, carrier names, people and figures are invented. The data is calibrated to the public profile of a US insurance-agency roll-up: about 250 agencies acquired from 2018 to 2026, about $700M of revenue over the last 12 months, about 2,900 FTE and an adjusted EBITDA margin in the high 20s. It does not use any real company's data. Regenerate it with `python3 gen.py` (seed 42).

Period: Jan 2021 to Nov 2026, monthly. Nov 2026 is the last closed month. Currency: USD.

## How it maps to the platform architecture

| Layer | Folder | What it represents |
|---|---|---|
| Raw | `raw/` | Monthly commission extracts from 4 agency management systems (AMS). Each system has its own layout, codes, date formats and file type, plus a GL opex extract. |
| Mapping rules | `mapping/` | The rules that live in Excel today: source agency codes, carrier aliases, line-of-business codes, transaction types and GL accounts mapped to standard values. |
| Gold | `gold/` | A clean star schema: the expected output of the Bronze→Silver→Gold pipeline. Raw reconciles to gold **to the cent** once duplicates are removed and the mappings are applied. |

The source layouts are illustrative. They are not the real export formats of Applied Epic, AMS360, HawkSoft or EZLynx.

### Raw extracts (deliberately inconsistent)
- `ams_applied_epic/epic_commission_extract.csv`: period as `YYYYMM`, short LOB codes (`CPKG`, `AUTOP`), carrier codes (`CO-13`), negative `CXL` chargeback lines.
- `ams_ams360/ams360_commission_statement.csv`: month-end US dates, free-text LOB, abbreviated upper-case carrier names, `$1,234.56` strings, some blank premiums.
- `ams_hawksoft/hawksoft_commissions.csv`: `Nov-2026` periods, truncated carrier names, an unmapped carrier alias (`Grt Lakes Mutual`).
- `ams_ezlynx/ezlynx_commissions.jsonl`: JSON Lines, amounts in cents, nested carrier object, coarse `commercial`/`health` lines that need `line_detail` to split.
- `gl/gl_opex_extract.csv`: GL entity codes, debit/credit columns, prior-period adjustment batches.
- `known_data_quality_issues.csv`: every issue injected, with row counts. Use it to show the data-quality view.

About 40% of agencies acquired on a legacy AMS migrate to Applied Epic 12–30 months after the deal. Their history is split across two systems, so the agency mapping matters.

## Gold tables

| Table | Grain | Key columns |
|---|---|---|
| `dim_agency` | agency (251 + `HQ`) | region, state, agency_profile, acquisition_date/cohort, acquired TTM revenue and EBITDA, EBITDA multiple, upfront consideration, earn-out max, deal-model Y1–Y3 revenue, original/current AMS, integration_status |
| `dim_carrier` | carrier (20, fictional) | carrier_type, preferred_partner |
| `dim_line_of_business` | sub-line | LOB → sub-line, typical commission rates |
| `dim_producer` | producer (~860) | agency, hire/termination date, primary LOB |
| `dim_date` | month | year, quarter |
| `fact_revenue_monthly` | month × agency × sub-line × carrier × revenue_type | written_premium, revenue, policy_count. Revenue types: New Business, Renewal, Fee Income, Contingent Commission |
| `fact_operating_expense_monthly` | month × agency × P&L line | amount, expense_class (Operating vs Non-recurring). Adjusted EBITDA excludes Non-recurring. `HQ` holds corporate costs. |
| `fact_budget_monthly` | month × agency (FY25–26) | budget revenue, opex, agency EBITDA |
| `fact_client_retention_monthly` | month × agency × LOB | active/new/lost clients, renewal-eligible and renewed policies |
| `fact_headcount_monthly` | month × agency | producers, service/admin staff, FTE |
| `fact_producer_monthly` | month × producer | book revenue, new business revenue, new policies |
| `fact_carrier_loss_ratio_annual` | year × agency × carrier | premium, loss ratio (drives contingent income the following spring) |

Key definitions:
- **Organic growth** = revenue growth of agencies owned for the whole of both periods.
- **Retention** = renewed ÷ renewal-eligible policies.
- **Adjusted EBITDA** = revenue − Operating expenses, including HQ.

## Storylines built into the data (what the NL engine should find)

| # | Story | Where it shows |
|---|---|---|
| 1 | **Organic growth is slowing**: 8.5% (2022) → 6.3% (2025) → 4.3% YTD 2026, as personal-lines rate increases fade and commercial rates soften | revenue + dim_agency |
| 2 | **Margin expansion through integration**: adjusted EBITDA margin rises from 22% (2021) to 28% (2026) as cost synergies land | opex |
| 3 | **Captive-conversion cohort**: 27 small personal-lines agencies all acquired Dec 2021. Margin climbs from 17% to 33%, but they lag the portfolio | agency_profile = "Captive conversion" |
| 4 | **Southeast personal-lines retention shock**: about 81% in 2024 vs about 88% everywhere else, after carrier pull-backs; recovers by 2026 | client_retention |
| 5 | **Contingent income wiped out**: Southeast carrier loss ratio jumps to about 0.80 in 2024 (cat losses), so Southeast profit-sharing in spring 2025 falls to about $0. A smaller Central dip follows the 2023 storm year. | loss_ratio + revenue |
| 6 | **Acquisitions below deal model**: 14 agencies lose a top producer after the deal. Vance Agency (Great Lakes, 2023) reaches about 74% of its Y2 model and Cortland & Pruitt (Southeast, 2023) about 78%, putting earn-outs at risk | dim_agency + revenue + dim_producer termination_date |
| 7 | **Star agencies**: 18 commercial/full-service agencies with outsized new business | revenue |
| 8 | **Benefits cross-sell**: commercial agencies grow Employee Benefits new business after 18 months on the platform | revenue by LOB |
| 9 | **2026 behind budget**: YTD revenue about 2.7% under plan | budget |
| 10 | **Seasonality**: January revenue about 30% above February (benefits and commercial renewals). Contingent income lands in March and April. | revenue |
| 11 | **Systems consolidation**: AMS migrations cut technology cost about 15% at migrated agencies | dim_agency + opex |

## Suggested pre-built dashboards

1. **Group performance (CEO/CFO)**: L12M revenue, run-rate, organic growth %, adjusted EBITDA and margin, actual vs budget, revenue trend by LOB and region.
2. **Organic vs acquired growth bridge**: prior-year revenue → acquired revenue + rate + new business − lost business → current. This is the view PE owners and lenders ask for first.
3. **M&A and deal performance**: actual vs deal model by agency and cohort, earn-out exposure, implied multiple on current EBITDA vs the multiple paid, integration status, a watchlist below 90% of model.
4. **Agency scorecard / league table**: all 251 agencies ranked on growth, margin, retention and revenue per FTE, with a growth-vs-margin quadrant and drill-through to an agency P&L.
5. **Retention and client health**: retention by LOB, region and cohort, lost-client trend, new vs lost clients.
6. **Carrier mix and contingent income**: carrier concentration, premium by carrier, contingent income vs loss ratio, preferred-partner share.
7. **Producer productivity**: book and new business per producer, new-hire ramp curves, producer departures linked to agency underperformance.
8. **Data quality and lineage**: rows by source AMS, mapping coverage and unmapped values, duplicates, migration timeline. This shows that the Excel mapping step is now governed and traceable.

## Demo question script (with expected answers)

- "What was our organic growth in 2025 vs 2024, and what's driving the slowdown?" → 6.3% vs 7.5%; personal-lines rate increases fading.
- "Which region had the worst personal lines retention in 2024?" → Southeast, about 81%.
- "Why did contingent income in the Southeast fall in 2025?" → 2024 carrier loss ratios of about 0.80.
- "Which acquisitions from 2022 to 2024 are tracking below their deal model in year 2?" → Vance Agency, Cortland & Pruitt, Vance Benefits Group, Ellison Agency, Kimball…
- "How has EBITDA margin for the captive conversion cohort changed since acquisition?" → 17% → 33%.
- "Are we ahead of budget this year? Which regions are behind?"
- "Who are our top 5 carriers by revenue and how concentrated are we?" → each of the top 5 is about 7–8%.
- "Show revenue per FTE by region" / "Rank agencies by margin and growth".
- "Did agencies that migrated to Applied Epic reduce technology spend?"
