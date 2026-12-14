from pathlib import Path

import duckdb
import pytest

from app.insurance import QUERIES


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def insurance_db():
    with duckdb.connect() as con:
        gold = sorted((ROOT / "data/insurance/gold").glob("*.csv"))
        assert len(gold) == 12
        for path in gold:
            con.execute(f'CREATE TABLE "{path.stem}" AS SELECT * FROM read_csv_auto(?)', [str(path)])
        yield con


@pytest.mark.parametrize("key, row, expected", [
    ("organic", 0, {0: "Portfolio", 1: 7.65, 2: 6.57}),
    ("retention", 0, {0: "Southeast", 1: pytest.approx(81.2, abs=0.05)}),
    ("contingent", 1, {0: 2025, 1: 6727.73, 2: pytest.approx(79.9, abs=0.05)}),
    ("deal", 0, {0: "Vance Agency", 3: pytest.approx(73.8, abs=0.05)}),
    ("deal", 1, {0: "Cortland & Pruitt Insurance", 3: pytest.approx(78.5, abs=0.05)}),
    ("captive", 0, {0: "2021", 1: pytest.approx(16.7, abs=0.05)}),
    ("captive", -1, {0: "2026", 1: pytest.approx(32.8, abs=0.05)}),
    ("budget", 0, {0: "Portfolio", 3: -2.65}),
    ("carrier", 0, {0: "Prairie Mutual", 2: pytest.approx(8.2, abs=0.05)}),
    ("carrier", 4, {0: "Summit National Insurance Co", 2: pytest.approx(7.3, abs=0.05)}),
    ("fte", 0, {0: "Southeast", 1: pytest.approx(238912, abs=0.5)}),
    ("rank", 0, {0: "Erie Insurance Associates", 2: 40.56, 3: 15.03}),
    ("migration", 0, {0: 58, 3: pytest.approx(-14.3, abs=0.05)}),
])
def test_scripted_gold_answers(insurance_db, key, row, expected):
    rows = insurance_db.execute(QUERIES[key].sql).fetchall()
    for column, value in expected.items():
        assert rows[row][column] == value
