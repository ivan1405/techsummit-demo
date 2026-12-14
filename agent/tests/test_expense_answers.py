from pathlib import Path

import duckdb
import pytest

from app.expense import QUERIES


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
