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

1. Ask “Are we ahead of budget this year? Which regions are behind?” Portfolio revenue is **2.65% below plan** through November.
2. Ask “Which region had the worst personal lines retention in 2024?” then “Why did contingent income in the Southeast fall in 2025?” Show weighted retention, prior-year loss ratios and next-year income.
3. Open **Lineage**, select `gold.fact_revenue_monthly` and trace the `revenue` column to the supplied synthetic gold CSV. Then open **Data quality** to see unresolved raw records, candidate mappings, and what to request from the source owner.
4. Open **Data Dictionary** to see the tagged `agency_president` column, or preview what happens if you drop `revenue` from the upstream snapshot in **Impact**.
5. For source onboarding, use the saved `brokerage` connection (seeded by `make check`) and its `agency_service_cases` table. Search mock Confluence for “service cases” to see the agency join key documented.

The other scripted questions cover comparable-cohort organic growth, Year 2 deal model, captive conversion EBITDA margin, carrier concentration, revenue per FTE, agency rankings, and technology costs before and after AMS migration. Organic growth and migration comparisons are descriptive: they do not prove rate or causal effects.

## Data origin and unresolved items

`data/insurance/{raw,mapping,gold}/` contains the supplied five extracts, six codebooks and twelve expected gold tables. This stage loads the gold CSVs into Bronze unchanged and publishes them as typed gold Parquet with `_data_origin=synthetic_snapshot`. Other layers, dictionary, contracts, and run history reflect that import. To regenerate the supplied material in place, use `python -m pip install numpy pandas` then `python data/insurance/gen.py`.

The current run lands the EZLynx, HawkSoft and AMS360 extracts and the carrier and line-of-business codebooks for an independent audit. Data quality and chat summarize `insurance_mapping_exceptions`; the table retains source dataset, record number (one-based, excluding headers), original row, and run ID. Candidate mappings have not been approved or applied. Snapshot totals do not come from those records. A future raw-to-gold conversion would handle them as follows:

| Unresolved input | Integration path |
|---|---|
| EZLynx `agency_fee` rows with no fee class (1,935 rows) | Supply `line_detail` or an explicit fee class, or a stable transaction ID and a supplemental classification extract. Until then, preserve the revenue under an unresolved LOB bucket rather than assigning it to Personal Lines, Commercial, or Benefits. |
| AMS360 blank written premium (323 delivered rows; 322 distinct) | Preserve commission; leave premium null. Ask for a corrected statement or a transaction-ID crosswalk to the originating policy transaction; a blank is not zero. |
| HawkSoft `Grt Lakes Mutual` alias (208 delivered rows; 207 distinct) | Propose `C002` for steward approval; store the mapping and approval as audit evidence. |
| GL differs from the reference by one cent | Compare rounded adjustment lines, record the variance, and agree an explicit tolerance or request a corrected extract. |

## Verification

Use `make test`, `cd ui && npm run build`, and `make up && make check`. With service-specific virtual environments use `make test PYTEST=.venv/bin/pytest`. The existing retail sample files under `data/sources` remain regression-test inputs; the insurance Compose stack does not mount them.
