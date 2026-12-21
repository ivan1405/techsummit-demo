#!/usr/bin/env python3
"""Smoke-test the demo through the UI's /api proxy and print the presenter's guided tour.

    python3 scripts/demo.py --check   # verify every feature the tour shows, exit 1 on failure
    python3 scripts/demo.py --tour    # print the tour and open the UI with the in-app tour started

Standard library only, so `make demo` runs without installing anything on the host.
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
import webbrowser

TOUR = [
    ("Chat", "#chat", 'Ask "What was the operating expense mix in the last 12 months?"'),
    ("Lineage", "#lineage", "Trace gold.fact_expense_mapped_monthly.rule_id to the versioned codebooks."),
    ("Data quality", "#quality", "Review AG055 RETRO. As Analyst, approve the suggestion and restore the baseline."),
    ("Data quality", "#quality", "Upload the Kendrick crosswalk and compare hires and terminations; reset it afterward."),
    ("Data dictionary", "#dictionary", "Preview mapped expenses and query individual rule versions."),
    ("Chat", "#chat", "Compare the McAllister as-reported and restated draws."),
]


def call(base: str, path: str, body: dict | None = None, method: str | None = None, timeout: float = 120,
         role="reader"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}/api{path}", data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Content-Type": "application/json", "X-Data-Role": role})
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
    yield "Highstreet pipeline completed", lambda: call(base, "/runs?limit=1")["runs"][0]["status"] == "COMPLETE"
    yield "Six facts reconcile at their stated grains", lambda: len(call(base, "/quality")["abry_reconciliation"]) == 6 and all(
        row["passed"] for row in call(base, "/quality")["abry_reconciliation"])
    queries = [
        ("What was the operating expense mix in the last 12 months?", "611"),
        ("What did the November 2026 Other OpEx heat map flag?", "93"),
        ("What was the November mapping workflow match rate, and what needs review?", "98.6"),
        ("How many agencies were flagged in the November compensation workbook?", "68"),
        ("How does the employee ID crosswalk change the Q3 compensation bridge for Kendrick?", r"13[,.]8"),
        ("Why did Adobe move from Supplies to Other Software at Bellamy?", "6600"),
        ("How would McAllister's SAL2 producer draws look under current rules?", "5105"),
    ]
    for question, expected in queries:
        yield question, lambda question=question, expected=expected: bool(re.search(expected, chat(base, question)))
    yield "Mapping column lineage reaches the versioned chart", lambda: "bronze.paycor_earnings_code_mapping_approved" in json.dumps(
        call(base, "/lineage/column?dataset=gold.fact_expense_mapped_monthly&column=rule_id"))
    yield "Baseline RETRO is open", lambda: any(
        row["earnings_code"] == "RETRO" and row["agency_id"] == "AG055"
        for row in call(base, "/quality")["abry_mapping_review"])
    yield "Payroll identifier is tagged", lambda: any(
        col["column_name"] == "employee_id" and col["pii"] == "employee_id"
        for table in call(base, "/dictionary?dataset=silver.paycor_earnings")["datasets"] for col in table["columns"])
    yield "No active baseline alerts", lambda: not call(base, "/alerts")["active"]
    yield "Monthly close includes both detail coverage stages", lambda: sorted(
        round(row["detail_pct"]) for row in call(base, "/quality")["hs_detail"]) == [59, 93]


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
    parser.add_argument("--url", default="http://localhost:3300")
    parser.add_argument("--check", action="store_true", help="smoke-test every feature the tour shows")
    parser.add_argument("--tour", action="store_true", help="print the tour and open the UI")
    parser.add_argument("--no-open", action="store_true", help="don't open a browser")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    wait_ready(base)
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
