# Insurance brokerage demo: 20-minute client run-of-show

## Before the call

Use the `insurance-demo` branch and Docker Compose v2. Stop any other stack bound to port 3000; the insurance project has its own volume but shares the usual local ports.

```sh
git switch insurance-demo
LLM_PROVIDER=none make up
make check
```

Open [the demo](http://localhost:3000). Check that the header says **Demo mode (no LLM)**, select **Reader · PII masked**, and leave the schedule off. `make check` seeds the saved `brokerage` connection, exercises mapping approval and late delivery, and restores the baseline on a successful check. Do it before screen sharing. This script uses the tabs directly, not the optional guided-tour overlay.

**Between demos:** If the alias is still approved, switch to **Analyst · PII visible** and use **Data quality → Restore baseline and rerun revenue**. If a simulated feed is late, use **Run history → Deliver now → Run pipeline now**. Switch back to **Reader · PII masked** and refresh the browser to clear the chat. To wipe the demo's lake, mapping approvals, run history, schedule and saved sources entirely, run these from the branch:

```sh
make insurance-demo-reset
LLM_PROVIDER=none make up
make check
```

## Presenter script

All quoted questions below work verbatim without a model. Type them in **Chat → Message** and click **Send**. If a configured model is slow or answers differently, use the exact wording in the no-LLM stack above; the answers run live, read-only SQL through MCP. The clicks and comparisons below don't depend on an LLM.

| Time | Exact question or click | Expected result and talking point |
|---|---|---|
| 00:00–01:00 | Open **Chat**. | “This is a synthetic brokerage roll-up. We're looking at the November 2026 close, in USD.” The four AMS deliveries and GL rebuild two Gold facts; the other ten Gold tables are labelled synthetic snapshots. |
| 01:00–04:00 | Ask **“Are we ahead of budget this year? Which regions are behind?”** Open **1 MCP tool call(s)** below the answer, then close it. | Through November: **$651.33M actual vs. $669.08M budget, 2.65% behind**. Central is furthest behind (**−4.22%**); Southeast is ahead (**+2.08%**). The comparison uses budgeted agency-months. Show the actual SQL and emphasize that this isn't a canned answer. |
| 04:00–07:00 | Ask **“Which region had the worst personal lines retention in 2024?”** Then **“Why did contingent income in the Southeast fall in 2025?”** | Southeast retention was **81.22%** vs. **87.53%–88.78%** elsewhere. The chart uses renewed divided by eligible policies. Southeast contingent income fell from **$1,431,089.34 in 2024** to **$6,727.73 in 2025**; the preceding weighted loss ratios were **56.42%** and **79.92%**. The comparison is consistent with the synthetic scenario, not proof that loss experience alone caused a real-world change. |
| 07:00–09:00 | Ask **“What was our organic growth in 2025 vs 2024, and what's driving the slowdown?”** | The comparable ownership cohort grew **7.65% in 2024** and **6.57% in 2025**, not the brief's illustrative **7.5% / 6.3%**. Personal Lines slowed from **10.38% to 7.27%** at baseline. Fading rates are a scenario assumption; the extracts don't isolate rates from volume or mix. |
| 09:00–11:00 | **Lineage → gold.fact_revenue_monthly → revenue**. Then select **carrier_id** in the same dataset. | Revenue traces through Silver to Applied Epic, AMS360, HawkSoft and EZLynx. `carrier_id` traces to the carrier codebook and shows the active CSV's SHA-256. In **Data quality → Financial reconciliation**, show exact revenue and **−1¢ GL**, inside the **1¢ per group / 1¢ net** tolerance. |
| 11:00–15:00 | **Data quality**: show the unresolved table. Switch the header to **Analyst · PII visible** and click **Approve Grt Lakes Mutual → C002 and rerun revenue**. Return to **Lineage → gold.fact_revenue_monthly → carrier_id**. Then **Data quality → Restore baseline and rerun revenue**. | HawkSoft goes from **64,601/64,808** carrier-bearing records mapped to **64,808/64,808**. The mapping hash changes, and reset restores both hash and coverage. Only revenue is rebuilt; GL and snapshots aren't rewritten. Do not approve a guess for the **1,935** ambiguous EZLynx `agency_fee` records: request `line_detail` or a transaction ID plus a classification feed. AMS360 has **323** delivered blank-premium rows but **322** distinct ones: Silver removes one exact duplicate, keeps commission and leaves premium null. |
| 15:00–17:00 | **Data dictionary → Search the data dictionary → agency_president**. Show **Analyst · PII visible**, then switch to **Reader · PII masked**. | The `agency_president` sample in `gold.dim_agency` goes from visible to masked. The role picker demonstrates governance with fictional data, not production authentication. |
| 17:00–20:00 | **Run history → Source deliveries → hawksoft_commissions → Simulate late delivery → Run pipeline now**. Show the alert; click **Deliver now** on that row and **Run pipeline now** again. | The replay reuses the previous Bronze delivery and raises a critical alert; after delivery and rerun, the latest run has no active alerts. The simulated SLAs are **32 days per AMS** and **35 days for GL**; this is delivery timing, not a change to the accounting close. Close with “What would we need from your AMS to resolve the remaining classifications?” |

If short on time, keep the budget, retention, mapping approval and rollback; show the other steps during Q&A. If a chart or screen is unavailable, read the verified numbers above and use the results table or MCP tool output. Do not represent an unexecuted approval as completed.

### Optional: explore a table from the data dictionary (about 2 minutes)

1. In **Data dictionary**, search for `gold.dim_agency` and click **Preview**. The first 50 rows load on demand. Scroll to `agency_president`: Reader sees masked names; switching to Analyst reloads the preview with the fictional names visible. Switch back to Reader.
2. Click **Query** and replace the starter SQL with `SELECT region, COUNT(*) AS agencies FROM gold.dim_agency GROUP BY region ORDER BY agencies DESC`. Click **Run query** or press **Ctrl/Cmd+Enter**. Show the regional counts and execution time. **Reset** restores the starter SQL.
3. Click **Ask in chat** to draft a question about the agency table. Edit it if needed, then click **Send** when ready. Preview and Query are available on the MCP-queryable Gold and lineage tables and do not require an LLM.

### Optional: onboard a carrier claims file (about 4 minutes)

1. Open **Data dictionary → + Add data source → File upload**. Choose [`carrier_claims_2024.json`](../data/insurance/samples/carrier_claims_2024.json) and use dataset name `carrier_claims_2024`. Click **Profile source**: there are **17 rows**, but only **16 distinct claim IDs**. The repeated record is an exact duplicate. `cat_event_code` is blank on eight routine claims by design (47.1% of the upload).
2. Click **Suggest linkages with AI**. Verify that the **Join key** targets are `gold.dim_agency.agency_id`, `gold.dim_carrier.carrier_id`, `gold.dim_line_of_business.sub_line_code`, and `gold.dim_date.period` for their matching fields. Leave all other fields as **New attribute**. Keep **Feeds dataset** set to `gold.carrier_claims_2024` so this creates a separate table rather than changing booked revenue or existing loss ratios.
3. Click **Validate → Generate plan**, check **I reviewed plan … and approve it for implementation**, then **Accept & implement** (or **Accept with warnings & implement** if applicable). Silver and Gold should each have **16 rows**. Click **Close and view dictionary**, switch to **Reader**, and search for `contact_name` to show the PII name tag and masked samples. Uploaded names are fictional.
4. With the LLM enabled, open **Chat** and ask: **“In gold.carrier_claims_2024, how many claims are tagged DEMO-SEP24-STORM, and what are total paid and case reserves in USD?”** Expect **8 claims**, **$324,700 paid**, and **$120,400 reserved**. This is an illustrative claims sample, not the source of the demo's published loss ratios. With the LLM off, show the profiled and landed rows and use these verified figures as a presenter reference; the no-LLM chat does not support this ad hoc query.
5. To repeat the upload, return to **Data dictionary** and click **Remove carrier_claims_2024** under **Onboarded sources**. Confirm the removal. If the table is still visible, use **Run history → Run pipeline now** and wait for the run to finish.
