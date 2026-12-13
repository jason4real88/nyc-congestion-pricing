import datetime

import duckdb
import pandas as pd
import pytest

from nyccp.ask import UnsafeSQL, check_sql, run_sql
from nyccp.ask_eval import results_match


@pytest.mark.parametrize("sql", [
    "SELECT 1; DROP TABLE zones",
    "DROP TABLE zones",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM read_parquet('~/secret.parquet')",
    "COPY zones TO 'out.csv'",
    "ATTACH 'other.db'",
    "SELECT getenv('ANTHROPIC_API_KEY')",
    "INSTALL httpfs",
])
def test_unsafe_sql_rejected(sql):
    with pytest.raises((UnsafeSQL, duckdb.Error)):
        check_sql(sql)


def test_safe_sql_passes():
    sql = "WITH a AS (SELECT 1 AS offset_value) SELECT * FROM a ORDER BY 1;"
    assert check_sql(sql) == sql.rstrip(";")


def test_run_sql_limits_rows():
    con = duckdb.connect()
    assert len(run_sql(con, "SELECT * FROM range(5000)", max_rows=10)) == 10


def test_results_match_ignores_names_order_and_extra_columns():
    gold = pd.DataFrame({"borough": ["Queens", "Bronx"], "trips": [10, 20]})
    pred = pd.DataFrame({"n": [20.0, 10.0], "zone_count": [3, 4], "Borough": ["bronx", "queens"]})
    assert results_match(gold, pred)


def test_results_match_numeric_tolerance_and_mismatch():
    gold = pd.DataFrame({"mph": [8.123456]})
    assert results_match(gold, pd.DataFrame({"x": [8.1234561]}))
    assert not results_match(gold, pd.DataFrame({"x": [8.13]}))
    assert not results_match(gold, pd.DataFrame({"x": [8.123456, 1.0]}))
    assert not results_match(gold, None)


def test_results_match_dates():
    gold = pd.DataFrame({"d": [datetime.date(2025, 1, 5)]})
    assert results_match(gold, pd.DataFrame({"day": [pd.Timestamp("2025-01-05")]}))


def test_results_match_year_returned_as_text():
    gold = pd.DataFrame({"yr": [2024, 2025], "mph": [8.03, 8.02]})
    assert results_match(gold, pd.DataFrame({"year": ["2025", "2024"], "speed": [8.02, 8.03]}))
    assert not results_match(gold, pd.DataFrame({"year": ["2024a", "2025"], "speed": [8.03, 8.02]}))
