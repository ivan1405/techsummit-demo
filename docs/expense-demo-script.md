# Expense mapping demo

## Start and reset

Run `make up` on `expense-demo` and open **http://localhost:3100**. The
separate `techsummit-expense` project does not use the insurance lake.
Set `LLM_PROVIDER=anthropic` and supply the key in the ignored `.env` for
Claude, or use `LLM_PROVIDER=none` for vetted live SQL and deterministic
mapping suggestions. `make check` runs baseline checks.

After the approval, select **Restore baseline mapping** in **Data quality**
as Analyst. For a complete expense-only wipe, run `make expense-demo-reset`
then `make up`.

## 20-minute walkthrough

1. **Lineage (5 minutes).** Select `gold.fact_pnl_mapped_monthly`, then its
   `amount`, `mapping_rule_id` and `mapping_version` columns. Trace ERP,
   trial-balance YTD differencing and payroll through the versioned codebooks.
   Under **Data quality**, compare the three facts with the supplied Gold:
   352,078 P&L rows, 498 exception rows and 6,883 reconciliation rows. The
   comparison ignores generated exception IDs and row order.
2. **Mapping approval (5 minutes).** In **Data quality**, locate **6455 IT
   Consulting**, click **Suggest mapping with AI**, and compare the recommendation
   and rationale with the supplied **6110**. No data changes until the Analyst
   clicks **Approve … and rerun**. The 60 open 6455 records leave suspense
   (120 → 60 open local-mapping records total). The version changes and
   the new rule is queryable in Gold. Restore the baseline before continuing.
3. **Expense questions (7 minutes).** Ask the questions below in **Chat**.
   Expand **SQL** and **MCP tool call(s)** to show the figures behind the answer.
4. **Restatement (3 minutes).** Ask the final question and compare historical
   effective-dated versus current rules. At the account grain, $4,693,312.92
   moves from 5150 to 5000 and $136,840.26 from 5300 to 6110. These are
   reclassifications, not new spending. The supplied Gold itself already uses
   current payroll rules, so it is not the as-reported reference.

Optional: in **Data quality → Review payroll reconciliation**, select
**BR183 2026-09** as Analyst. Ledger exceeds payroll by **$2,395.05**.
Record a reason and click **Mark resolved**. This records a review, not a journal
adjustment; the variance does not change. **Reopen break** restores the open
status and keeps both actions in the audit table.

Optional: in **Data quality → November 2026 trial-balance delivery** as Analyst,
upload [the BR039 sample](../data/expense/samples/br039_nov_2026_trial_balance.csv).
The intake lands the file as a versioned Bronze object and re-differences the YTD
balances. BR039's estimate is replaced by a trial-balance result, and the late
submission count drops from three to two. **Reset trial-balance upload** restores
the estimate. The sample is synthetic, based on October activity plus 4%.

| Exact question | Baseline takeaway |
|---|---|
| Why did operating expenses grow faster than revenue in the last 12 months? | Dec 2025–Nov 2026 versus prior 12 months: adjusted opex +16.04%, revenue +15.38%. Adjusted EBITDA margin declined from 27.32% to 26.91%. |
| Split the cost increase between acquired branches and same-store. | Acquired: $64.55m (66.52%); same-store including HQ: $32.49m (33.48%). |
| How has health cost per employee changed since 2024? | Annualized cost per enrolled employee: $12,960, $14,160, and $15,600 in 2024, 2025, and 2026. Use matched Jan–Nov windows and distinguish this from cost per all employees. |
| Which branches have expenses we can't explain below the trial balance, and how much? | About $76.3m, or 10.81%, of expense has summary-only detail, including pre-cutover ERP, TB and estimates. The answer also lists the largest TB branch gaps. |
| Show open mapping exceptions and the suggested fix. | 6455 → 6110 (60 records), 62100 → 6500 (30), 466 → 6100 (30). Suggestions are unapproved; late TB and payroll reconciliation are separate issues. |
| What would the 2024 P&L look like under today's mapping rules? | Compare the two 2024 rule bases by reporting line, not current and historical actuals. |

The data are synthetic and denominated in USD. Summary-only does not mean
unmapped, and aggregate changes do not establish causation. The remaining
Gold tables, including payroll drivers and AP vendor spend, are supplied
snapshots. Employee detail stays outside the SQL catalog.
