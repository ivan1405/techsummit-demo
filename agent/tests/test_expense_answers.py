import asyncio
from pathlib import Path

import duckdb
import pytest

from app import demo, mcp_tools
from app.expense import QUERIES, query_expense_metric


@pytest.fixture(scope="module")
def expense_db():
    root = Path(__file__).resolve().parents[2] / "data/expense/gold"
    with duckdb.connect() as con:
        con.execute("CREATE SCHEMA gold")
        for path in root.glob("*.csv"):
            with path.open() as source:
                has_account = "account" in source.readline().strip().split(",")
            dtype = ", types={'account': 'VARCHAR'}" if has_account else ""
            con.execute(f'CREATE TABLE gold."{path.stem}" AS SELECT * FROM read_csv_auto(?{dtype})', [str(path)])
        yield con


@pytest.mark.parametrize("key,expected", [
    ("growth", ("Adjusted operating expenses", 604877525.89, 701912431.19, 97034905.30, 16.04)),
    ("growth", ("Revenue", 832287738.57, 960316288.32, 128028549.75, 15.38)),
    ("bridge", ("Acquired", "Total", 64548827.58, 66.52)),
    ("bridge", ("Same-store incl. HQ", "Total", 32486077.72, 33.48)),
    ("health", ("2026", 15600.0, 12484.27, 63922.66)),
    ("coverage", (None, 251, 705725887.34, 76288258.23, 10.81)),
    ("branches", ("BR223", "Garrison Family Insurance", 3220884.45)),
    ("exceptions", ("Local account not in mapping", 6455, "IT Consulting", 60, 4, 56500.36, "6110", .86)),
    ("technology", ("Six months before to two months after", 110, 70, 347895.41)),
])
def test_vetted_expense_answers(expense_db, key, expected):
    assert expected in expense_db.execute(QUERIES[key].sql).fetchall()


def test_restatement_metric_and_demo_show_both_sides_by_account(expense_db, monkeypatch):
    expense_db.execute("""
        CREATE TABLE gold.fact_pnl_restatement_2024(account VARCHAR, as_reported DOUBLE, restated DOUBLE);
        INSERT INTO gold.fact_pnl_restatement_2024 VALUES
          ('5150', 5000000, 306687.08), ('5000', 10000000, 14693312.92),
          ('5300', 200000, 63159.74), ('6110', 400000, 536840.26),
          ('6410', 700000, 700000)
    """)

    async def query(name, *, sql):
        assert name == "query"
        cursor = expense_db.execute(sql)
        return {"columns": [column[0] for column in cursor.description], "rows": cursor.fetchall()}

    monkeypatch.setattr(mcp_tools, "call", query)
    monkeypatch.setattr(demo, "call", query)
    metric = asyncio.run(query_expense_metric.ainvoke({"metric": "restatement"}))
    assert metric["columns"] == ["account_code", "account_name", "pl_line", "as_reported_usd", "current_rules_usd", "change_usd"]
    expected = [("5000", 4693312.92), ("5150", -4693312.92), ("5300", -136840.26), ("6110", 136840.26)]
    assert [(row[0], row[-1]) for row in metric["rows"][:4]] == expected
    reply = asyncio.run(demo.answer("What would the 2024 P&L look like under today's mapping rules?"))
    for row in metric["rows"][:4]:
        assert f"| {row[0]} | {row[1]} | {row[2]} |" in reply
