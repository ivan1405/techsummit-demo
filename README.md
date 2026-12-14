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
