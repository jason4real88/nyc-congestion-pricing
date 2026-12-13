"""Score the question assistant against hand-written gold queries.

A question counts as correct when the assistant's result contains the gold
result: same rows (order ignored), with the gold columns matching some subset
of the assistant's columns (names ignored, extra columns allowed), numbers
equal within a relative 1e-4. For questions the data cannot answer, the
assistant is correct only if it declines.
"""
from __future__ import annotations

import datetime
import decimal
import itertools
import json
import math
import numbers
import re
import time

import pandas as pd

from . import config, db
from .ask import DEFAULT_MODEL, answer, run_sql

GOLD = config.ROOT / "data" / "gold" / "ask_questions.json"
REL_TOL = 1e-4
NUMERIC = re.compile(r"[-+]?\d+(\.\d+)?")


def _norm(v):
    if v is None or v is pd.NaT or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, (pd.Timestamp, datetime.datetime)):
        ts = pd.Timestamp(v)
        return ts.date().isoformat() if ts == ts.normalize() else ts.isoformat()
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, bool):
        return v
    if isinstance(v, (numbers.Number, decimal.Decimal)):
        return float(v)
    s = str(v).strip().lower()
    if NUMERIC.fullmatch(s):  # a year or count returned as text, e.g. '2024'
        return float(s)
    return s


def _equal(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=1e-9)
    return a == b


def _rows(df: pd.DataFrame, cols) -> list[tuple]:
    return [tuple(_norm(v) for v in row) for row in df[list(cols)].itertuples(index=False)]


def _sort_key(row):
    return tuple((0, round(v, 6)) if isinstance(v, float) else (1, str(v)) for v in row)


def _same_rows(a: list[tuple], b: list[tuple]) -> bool:
    if len(a) != len(b):
        return False
    return all(all(_equal(x, y) for x, y in zip(r, s))
               for r, s in zip(sorted(a, key=_sort_key), sorted(b, key=_sort_key)))


def results_match(gold: pd.DataFrame, pred: pd.DataFrame | None, max_perms: int = 50_000) -> bool:
    if pred is None or len(gold) != len(pred) or pred.shape[1] < gold.shape[1]:
        return False
    gold_rows = _rows(gold, gold.columns)
    # Gold columns may sit in any order among the prediction's columns.
    for n, cols in enumerate(itertools.permutations(pred.columns, gold.shape[1])):
        if n >= max_perms:
            break
        if _same_rows(gold_rows, _rows(pred, cols)):
            return True
    return False


def load_gold() -> list[dict]:
    return json.loads(GOLD.read_text())


def check_gold() -> pd.DataFrame:
    """Run every gold query (no API calls): each must execute and return rows."""
    con = db.connect()
    rows = []
    for q in load_gold():
        if q["gold_sql"] is None:
            continue
        df = run_sql(con, q["gold_sql"])
        rows.append({"id": q["id"], "rows": len(df), "cols": df.shape[1],
                     "preview": df.head(3).to_dict("records")})
    return pd.DataFrame(rows)


def _grade(con, q: dict, sql: str | None, result: pd.DataFrame | None) -> bool:
    if q["gold_sql"] is None:  # unanswerable from this data: the right move is to decline
        return sql is None
    return results_match(run_sql(con, q["gold_sql"]), result)


def rescore(model: str = DEFAULT_MODEL) -> pd.DataFrame:
    """Re-grade a saved run without calling the API: re-execute each saved query
    and compare it with the gold result again (after a grader or gold fix)."""
    path = config.RESULTS / "tables" / f"ask_eval_{model}.csv"
    df = pd.read_csv(path)
    con = db.connect()
    gold = {q["id"]: q for q in load_gold()}
    for i, r in df.iterrows():
        sql = r["sql"] if isinstance(r["sql"], str) else None
        try:
            result = run_sql(con, sql) if sql else None
        except Exception:  # the saved query failed on the original run too
            result = None
        df.loc[i, "correct"] = _grade(con, gold[r["id"]], sql, result)
    df.to_csv(path, index=False)
    print(f"{model}: {df['correct'].sum()}/{len(df)} correct after re-grading")
    return df


def run(model: str = DEFAULT_MODEL, effort: str = "medium", out_name: str | None = None) -> pd.DataFrame:
    con = db.connect()
    rows = []
    for q in load_gold():
        t0 = time.time()
        a = answer(q["question"], model=model, con=con, effort=effort)
        ok = _grade(con, q, a.sql, a.result)
        rows.append({
            "id": q["id"], "category": q["category"], "question": q["question"],
            "correct": ok, "attempts": a.attempts, "error": a.error,
            "sql": a.sql, "explanation": a.explanation,
            "input_tokens": a.input_tokens, "output_tokens": a.output_tokens,
            "cost_usd": round(a.cost_usd, 5), "seconds": round(time.time() - t0, 1),
        })
        print(f"{q['id']:>3} {'OK ' if ok else 'XX '} {q['question'][:70]}", flush=True)
    df = pd.DataFrame(rows)
    out = config.RESULTS / "tables" / f"{out_name or 'ask_eval_' + model}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"\n{model}: {df['correct'].sum()}/{len(df)} correct, "
          f"${df['cost_usd'].sum():.3f}, {df['input_tokens'].sum():,} in / {df['output_tokens'].sum():,} out tokens")
    return df
