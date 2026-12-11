#!/usr/bin/env python3
"""Smoke-test the demo through the UI's /api proxy and print the presenter's guided tour.

    python3 scripts/demo.py --check   # verify every feature the tour shows, exit 1 on failure
    python3 scripts/demo.py --tour    # print the tour and open the UI with the in-app tour started

Standard library only, so `make demo` runs without installing anything on the host.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import webbrowser

TOUR = [
    ("Chat", "#chat", 'Ask "Are we ahead of budget this year?" then drill into Southeast retention. Expand the SQL and MCP calls.'),
    ("Lineage", "#lineage", "Trace gold.fact_revenue_monthly.revenue to the supplied synthetic snapshot."),
    ("Data dictionary", "#dictionary",
     "Personal data is tagged (PII) and masked for the reader role. Switch to Analyst in the header to see raw "
     "values. Click ? next to a column to ask how it is calculated."),
    ("Onboard a source", "#dictionary",
     "+ Add data source > Saved connection 'brokerage', table agency_service_cases. "
     "Review the suggested agency link, validate, approve, then Accept & implement."),
    ("Impact analysis", "#impact", "Preview dropping revenue from bronze.fact_revenue_monthly_snapshot."),
    ("Data quality", "#quality", "Show unresolved EZLynx fees and which extra source fields would let a steward map them."),
    ("Run history", "#runs",
     "Simulate late delivery for fact_revenue_monthly_snapshot, then Run pipeline now. "
     "The alert shows the previous delivery was reused. Deliver now clears the simulation."),
    ("Chat", "#chat", 'Ask "Is any data late?" and "What changed since the last run?".'),
]


BROKERAGE = {"name": "brokerage", "url": "postgresql://reader:reader@source-db:5432/erp",
             "description": "Agency service read replica (demo Postgres)"}


def seed(base: str) -> None:
    """Save the demo Postgres connection for the onboarding walkthrough."""
    if not any(c["name"] == BROKERAGE["name"] for c in call(base, "/connections")):
        call(base, "/connections", BROKERAGE)


def call(base: str, path: str, body: dict | None = None, method: str | None = None, timeout: float = 120):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}/api{path}", data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read() or b"null")


def wait_ready(base: str, timeout: float = 180) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            if call(base, "/health", timeout=5).get("status") == "ok" and call(base, "/runs?limit=1", timeout=10):
                return
        except (OSError, ValueError, urllib.error.URLError):
            pass
        if time.time() > deadline:
            sys.exit(f"The stack at {base} is not ready. Run `make up` and check `docker compose logs`.")
        time.sleep(3)


def chat(base: str, question: str) -> str:
    # Just under the UI proxy's 180 s, so a hanging LLM still gets its demo-mode fallback (LLM_DEADLINE_S).
    return call(base, "/chat", {"messages": [{"role": "user", "content": question}]}, timeout=175)["reply"]


def checks(base: str):
    yield "Pipeline ran", lambda: call(base, "/runs?limit=5")["runs"][0]["status"] == "COMPLETE"
    yield "Chat answers from insurance gold", lambda: "Southeast" in chat(
        base, "Which region had the worst personal lines retention in 2024?")
    yield "Column lineage reaches the synthetic snapshot", lambda: "bronze.fact_revenue_monthly_snapshot" in json.dumps(
        call(base, "/lineage/column?dataset=gold.fact_revenue_monthly&column=revenue"))
    yield "Dictionary has PII tags", lambda: any(
        c.get("pii") for d in call(base, "/dictionary")["datasets"] for c in d["columns"])
    yield "Data contracts evaluated", lambda: bool(call(base, "/contracts"))
    yield "Unresolved mappings have candidate codes and an integration path", lambda: any(
        r["mapping_status"] == "unresolved" and r["candidate_mappings"] == "CL-FEE, EB-FEE, PL-FEE"
        and "line_detail" in r["integration_suggestion"] for r in call(base, "/quality")["mapping_exceptions"])
    yield "Saved brokerage connection lists agency cases", lambda: "agency_service_cases" in json.dumps(
        call(base, f"/connections/{BROKERAGE['name']}/schema"))
    yield "Insurance Confluence docs searchable", lambda: bool(call(base, "/confluence/search?q=service%20cases"))
    yield "Schedule API", lambda: "enabled" in call(base, "/schedule")
    yield "Alerts API", lambda: "active" in call(base, "/alerts")
    yield "Chat answers alert questions", lambda: "alert" in chat(base, "Is any data late?").lower()


def run_checks(base: str) -> bool:
    ok = True
    for name, check in checks(base):
        try:
            passed, detail = bool(check()), ""
        except Exception as exc:  # noqa: BLE001 - report every failing check, not just the first
            passed, detail = False, f" ({exc})"
        ok &= passed
        print(f"  {'ok ' if passed else 'FAIL'} {name}{detail}")
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:3000")
    parser.add_argument("--check", action="store_true", help="smoke-test every feature the tour shows")
    parser.add_argument("--tour", action="store_true", help="print the tour and open the UI")
    parser.add_argument("--no-open", action="store_true", help="don't open a browser")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    wait_ready(base)
    seed(base)
    if args.check:
        print("Checking the demo:")
        if not run_checks(base):
            sys.exit("Some checks failed: see `docker compose logs`.")
    if args.tour:
        print(f"\nThe demo is ready at {base}. Guided tour (also in the app: Tour button in the header):")
        for i, (title, anchor, text) in enumerate(TOUR, 1):
            print(f"\n  {i}. {title}  {base}/{anchor}\n     {text}")
        print("\nWithout an LLM key the chatbot runs in demo mode. Stop with `make down`; start fresh with `make demo`.")
        if not args.no_open:
            webbrowser.open(f"{base}/?tour=1#chat")


if __name__ == "__main__":
    main()
