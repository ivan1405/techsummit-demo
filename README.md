# Highstreet monthly-close demo

A standalone synthetic expense-mapping demo. See the [dataset brief](data/abry/README.md)
and [presenter script](docs/hs-demo-script.md).

```sh
make up
make check
```

Open **http://localhost:3300**. The `techsummit-hs` Compose project uses its
own lake and loopback host ports (agent 8380, MCP 8300, S3 8633, Confluence 8395).
The separate Abry, expense and insurance stacks are not needed.

## Browser regression tests

Run `npm ci --prefix e2e`, `npx --prefix e2e playwright install chromium`, then
`make e2e`. The target builds an isolated Compose project with its own lake
and a free loopback port, runs Playwright with the LLM disabled, and removes
only the test project. It does not use the running demos or their credentials.

For future workflow changes, add a regression test, run the affected Python
suite and browser scenarios, and use Devin's testing agent for an independent
browser check when available. The hosted **e2e** job runs on every push to this
demo branch regardless of whether a testing agent is available.

Bronze retains NetSuite, Tipalti, Concur, Paycor, and the trial balances, plus
versioned mappings. Silver normalizes source keys and trial-balance activity.
Gold rebuilds the mapped expenses and supporting facts. The workflow and heat map
use supplied evidence; the fully linked bridge is a labelled reference snapshot.
The last close is November 2026; amounts are USD.

In **Data quality**, review Paycor suggestions and approve a versioned rule as
Analyst. Suggestions do not apply automatically. Review November heat-map flags,
or upload the Kendrick employee ID crosswalk and reset it after the demo.
The Reader/Analyst selector is a local demo control, not authentication.
Use an ignored `.env` for model configuration; no key is required to run vetted
live SQL or the deterministic suggestion fallback.

Run `make test PYTEST=.venv/bin/pytest` with per-service virtual environments,
`npm --prefix ui run build`, and `make check` for verification.
