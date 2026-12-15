# Expense mapping demo

A standalone synthetic expense-mapping demo. See the [dataset brief](data/expense/README.md)
and [presenter script](docs/expense-demo-script.md).

```sh
make up
make check
```

Open **http://localhost:3100**. The `techsummit-expense` Compose project uses its
own lake and loopback host ports (agent 8180, MCP 8100, S3 8433, Confluence 8195).
The separate `insurance-demo` branch and its running stack are not needed.

## Browser regression tests

Run `npm ci --prefix e2e`, `npx --prefix e2e playwright install chromium`, then
`make e2e`. The target builds an isolated Compose project with its own lake
and a free loopback port, runs Playwright with the LLM disabled, and removes
only the test project. It does not use the running demos or their credentials.

For future workflow changes, add a regression test, run the affected Python
suite and browser scenarios, and use Devin's testing agent for an independent
browser check when available. The hosted **e2e** job runs on every push to this
demo branch regardless of whether a testing agent is available.

Bronze retains delivered ERP, trial balance and payroll files along with versioned
codebooks. Silver normalizes source keys, payroll roles and year-to-date balances.
Gold rebuilds monthly P&L, exceptions and payroll reconciliation. Other supplied
Gold datasets are labelled snapshots. The last close is November 2026; amounts are USD.

In **Data quality**, review suspense suggestions and approve a versioned rule as
Analyst. Suggestions do not apply automatically. Restore the baseline in the same
panel. The Reader/Analyst selector is a local demo control, not authentication.
Use an ignored `.env` for model configuration; no key is required to run vetted
live SQL or the deterministic suggestion fallback.

Run `make test PYTEST=.venv/bin/pytest` with per-service virtual environments,
`npm --prefix ui run build`, and `make check` for verification.
