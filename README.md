# Insurance brokerage demo

This branch is a standalone, synthetic insurance demo. All agencies, carriers, people, and figures are fictional. The illustrative AMS formats are not vendor export specifications. See [the dataset brief](data/insurance/README.md) for tables and scenarios.

## Run the demo

```sh
make up
make check
```

Open http://localhost:3000 and start the guided tour. `make demo` first resets **this demo’s** lake, then starts, checks, and opens the app. The Compose project is `techsummit-insurance` with a separate named lake volume. It uses the same local ports as the retail stack; stop the retail stack before running this one. The UI is on 3000, agent API on 8080, MCP on 8000, and mock Confluence on 8095. All host ports bind to loopback by default.

The branch defaults to `LLM_PROVIDER=none`: supported questions run live read-only DuckDB SQL through MCP without a model or API key. Configure an approved LLM in `.env` for other questions; the same scripted answers are used as fallback. The last closed month is **November 2026** and currency is **USD**.

## Walkthrough

For the timed client rehearsal, see the [20-minute presenter script](docs/insurance-demo-script.md).

1. Ask “Are we ahead of budget this year? Which regions are behind?” Portfolio revenue is **2.65% below plan** through November.
2. Ask “Which region had the worst personal lines retention in 2024?” then “Why did contingent income in the Southeast fall in 2025?” Show weighted retention, prior-year loss ratios and next-year income.
3. Open **Lineage**, select `gold.fact_revenue_monthly` and trace `revenue` to the four AMS deliveries. Trace `carrier_id` to the versioned carrier codebook. Then open **Data quality** to see unresolved records and what to request from the source owner.
4. In **Data quality**, switch to **Analyst** and approve `Grt Lakes Mutual → C002`. Only revenue reruns; look for full HawkSoft carrier coverage and a new CSV version on the `carrier_id` lineage. Use **Restore baseline and rerun revenue** to repeat the demo. The role picker is for the local demo, not production authentication.
5. Open **Data Dictionary** to compare reader and analyst samples for the tagged `agency_president` column, or use **Impact** to preview dropping `AgencyCommission` from the Applied Epic extract.
6. For source onboarding, use the saved `brokerage` connection (seeded by `make check`) and its `agency_service_cases` table. Search mock Confluence for “service cases” to see the agency join key documented.

The other scripted questions cover comparable-cohort organic growth, Year 2 deal model, captive conversion EBITDA margin, carrier concentration, revenue per FTE, agency rankings, and technology costs before and after AMS migration. Organic growth and migration comparisons are descriptive: they do not prove rate or causal effects.

## Data origin and unresolved items

`data/insurance/{raw,mapping,gold}/` contains the five extracts, six codebooks and twelve reference gold tables. Bronze preserves source files. Silver parses each delivery, removes exact duplicate rows and normalizes dates and money to integer cents. Gold rebuilds revenue and operating expenses from Silver and the codebooks. These two facts are labelled `reconstructed_from_deliveries`; the other ten are labelled `synthetic_snapshot`. The two supplied financial facts are only reconciliation references, not transformation inputs. To regenerate the supplied material in place, use `python -m pip install numpy pandas` then `python data/insurance/gen.py`.

Each codebook is retained under `<codebook>/versions/<sha256>.csv` in Bronze. Column lineage links mapped fields to the codebook columns and version. SQL table `insurance_rule_usage` lists the exact rules (CSV version plus one-based data row), their inputs and outputs, and application counts per gold field and run. Approving the alias writes a new CSV version and reuses the latest Silver deliveries; GL and the ten snapshots are not rewritten. Restoring the baseline selects the original CSV; historical versions and lineage remain available.

Data quality and chat summarize `insurance_mapping_exceptions`; it preserves source dataset, record number (one-based, excluding headers), original row and run ID. Unapproved mappings stay in explicit unresolved buckets:

| Unresolved input | Integration path |
|---|---|
| EZLynx `agency_fee` rows with no fee class (1,935 rows) | Supply `line_detail` or an explicit fee class, or a stable transaction ID and a supplemental classification extract. Until then, preserve the revenue under an unresolved LOB bucket rather than assigning it to Personal Lines, Commercial, or Benefits. |
| AMS360 blank written premium (323 delivered rows; 322 distinct) | One blank-premium record is an exact duplicate. The audit counts both delivered copies; Silver removes one. Commission is retained and premium stays null. Ask for a corrected statement or a transaction-ID crosswalk; a blank is not zero. |
| HawkSoft `Grt Lakes Mutual` alias (208 delivered rows; 207 distinct) | Propose `C002` for steward approval; store the mapping and approval as audit evidence. |

### Reconciliation and close SLAs

Revenue reconciles exactly in cents by month, agency, and revenue type after excluding the unresolved bucket amounts from both sides at that comparable grain. The reference has no unresolved flag; for affected groups the bucket amount comes from the delivered source, so this does not assert a reference match for an ambiguous carrier or sub-line. Groups without unresolved records additionally reconcile at full fact grain. Known written premiums reconcile by month, agency and revenue type; groups with a missing premium are excluded from that measure, not from commission. Reconciling GL permits at most one cent per month/agency/account and at most one cent net across the ledger: rounded prior-period correction entries produce nine cents of absolute variance and **−1¢ net**. See `insurance_reconciliation` for counts and tolerances.

The synthetic close SLAs are 32 elapsed days per AMS and 35 for GL, measured from the modeled last delivery, not from the accounting period or wall-clock November 2026. In **Run history**, simulate a late AMS or GL delivery to reuse its prior Bronze object and raise an alert, then use **Deliver now** to end the simulation and rerun. No source or accounting month advances automatically.

## Verification

To run the browser regressions, use `npm ci --prefix e2e`,
`npx --prefix e2e playwright install chromium`, then `make e2e`.
This uses an isolated Compose project, a fresh lake, a free loopback port,
and no LLM credentials. It removes only the test project after the run.

For future workflow changes, add a regression test, run the affected Python
suite and browser scenarios, and use Devin's testing agent for an independent
browser check when available. The hosted **e2e** job runs on every push to this
demo branch regardless of whether a testing agent is available.

Use `make test`, `cd ui && npm run build`, and `make up && make check`. With service-specific virtual environments use `make test PYTEST=.venv/bin/pytest`. The existing retail sample files under `data/sources` remain regression-test inputs; the insurance Compose stack does not mount them.
