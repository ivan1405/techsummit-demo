import asyncio
import csv
from pathlib import Path

import duckdb
import pytest

from app import demo, mcp_tools
from app.abry import QUERIES, QUESTIONS, query_abry_metric


@pytest.fixture(scope="module")
def reference_db():
    root = Path(__file__).resolve().parents[2] / "data/abry"
    with duckdb.connect() as con:
        con.execute("CREATE SCHEMA gold")
        for path in (root / "gold").glob("*.csv"):
            with path.open() as source:
                columns = next(csv.reader(source))
            types = ", ".join(f"'{column}': 'VARCHAR'" for column in ("gl_account", "from_gl", "to_gl") if column in columns)
            override = f", types={{{types}}}" if types else ""
            con.execute(f'CREATE TABLE gold."{path.stem}" AS SELECT * FROM read_csv_auto(?{override})', [str(path)])
        yield con


@pytest.mark.parametrize("metric,expected", [
    ("heatmap", ("Total", 93)),
    ("heatmap", ("Needs review", 41)),
    ("workflow", ("Total", 6569, 94, 98.6)),
    ("automation", ("Total", 6569, 94, 98.6, 6136, 339, 0)),
    ("comp", ("Total", 250, 68, 3649)),
])
def test_reference_figures(reference_db, metric, expected):
    assert any(row[:len(expected)] == expected for row in reference_db.execute(QUERIES[metric].sql).fetchall())


def test_workflow_summary_distinguishes_total_items_from_matches(reference_db, monkeypatch):
    async def query(name, *, sql):
        assert name == "query"
        cursor = reference_db.execute(sql)
        return {"columns": [column[0] for column in cursor.description], "rows": cursor.fetchall()}

    monkeypatch.setattr(demo, "call", query)
    monkeypatch.setattr(mcp_tools, "call", query)
    expected = "6,569 items: 98.6% matched an approved rule or a ≥90%-confidence proposal; 94 need review"
    assert asyncio.run(query_abry_metric.ainvoke({"metric": "workflow"}))["summary"] == expected
    reply = asyncio.run(demo.answer(QUESTIONS["workflow"]))
    assert expected in reply
    assert expected in asyncio.run(demo.answer(QUESTIONS["automation"]))
    assert "6,569 items were mapped" not in reply


def test_restatement_routes_to_account_level_metric(monkeypatch):
    async def query(name, *, sql):
        assert name == "query" and sql == QUERIES["restatement"].sql.strip()
        assert "from_gl" in sql and "to_gl" in sql
        return {"columns": ["from_gl", "to_gl", "reclassified_usd"], "rows": [["5100", "5105", 453475.0]]}

    monkeypatch.setattr(demo, "call", query)
    reply = asyncio.run(demo.answer("How would McAllister's SAL2 producer draws look under current rules?"))
    assert "| 5100 | 5105 | 453,475.00 |" in reply
