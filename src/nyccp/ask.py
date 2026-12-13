"""Ask the trip data a question in plain English.

Claude writes one DuckDB query against the documented views; the query is
checked (a single SELECT, no file or system access) and run on a read-only
connection. If it fails, the error goes back to Claude once for a fix.
"""
from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, field

import anthropic
import duckdb
import pandas as pd
from pydantic import BaseModel, Field

from . import db

DEFAULT_MODEL = os.environ.get("NYCCP_MODEL", "claude-opus-5-5")
# USD per million tokens.
PRICING = {
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_read": 0.10, "cache_write": 2.50},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
}
MAX_ROWS = 1000
TIMEOUT_S = 60

FORBIDDEN = re.compile(
    r"\b(read_\w+|glob|copy|attach|detach|install|load|pragma|set|reset|export|import|create|insert|"
    r"update|delete|drop|alter|call|checkpoint|vacuum|getenv|sniff_csv|query_table|query)\s*\(?",
    re.IGNORECASE,
)

RULES = """\
Rules:
- Write exactly one DuckDB SELECT statement (WITH is fine). Use only the views above.
- Rows are aggregates. A per-trip average is a ratio of sums, e.g. sum(fare) / sum(trips),
  never avg(fare). Average speed in mph is sum(miles) / (sum(secs) / 3600).
- `date` columns are DATE. od_month.month is text 'YYYY-MM'.
- Congestion pricing began on 2025-01-05. Unless the question says otherwise, "before" means
  calendar year 2024 and "after" means 2025-01-05 to 2025-12-31.
- "Uber/Lyft" or "ride-hail" means service = 'fhvhv'; "taxi" or "yellow cab" means service = 'yellow'.
  If the question names neither, include both services.
- Do not round. Give every output column a short readable name.
- If the question cannot be answered from these views, return sql = null and say why.
"""


class SQLAnswer(BaseModel):
    sql: str | None = Field(description="One DuckDB SELECT statement, or null if unanswerable")
    explanation: str = Field(description="One sentence: what the query computes and any assumption made")


def system_prompt(con) -> str:
    return (
        "You answer questions about New York City yellow-taxi and Uber/Lyft trips, 2023-2026, "
        "by writing SQL for DuckDB.\n\n<schema>\n" + db.schema_text(con) + "</schema>\n\n" + RULES
    )


class UnsafeSQL(ValueError):
    pass


def check_sql(sql: str) -> str:
    sql = sql.strip().rstrip(";")
    stmts = duckdb.extract_statements(sql)
    if len(stmts) != 1 or stmts[0].type != duckdb.StatementType.SELECT:
        raise UnsafeSQL("only a single SELECT statement is allowed")
    if m := FORBIDDEN.search(sql):
        raise UnsafeSQL(f"'{m.group(1)}' is not allowed")
    return sql


def run_sql(con, sql: str, max_rows: int = MAX_ROWS, timeout_s: float = TIMEOUT_S) -> pd.DataFrame:
    sql = check_sql(sql)
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        return con.execute(f"SELECT * FROM ({sql}) LIMIT {max_rows}").df()
    finally:
        timer.cancel()


def cost_usd(usage, model: str) -> float:
    p = PRICING.get(model)
    if p is None or usage is None:
        return 0.0
    return (
        (usage.input_tokens or 0) * p["input"]
        + (usage.output_tokens or 0) * p["output"]
        + (getattr(usage, "cache_read_input_tokens", 0) or 0) * p["cache_read"]
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * p["cache_write"]
    ) / 1e6


@dataclass
class Answer:
    question: str
    sql: str | None = None
    explanation: str = ""
    result: pd.DataFrame | None = None
    error: str | None = None
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    log: list = field(default_factory=list)

    def __getitem__(self, k):  # cli convenience
        return getattr(self, k)


def answer(question: str, model: str = DEFAULT_MODEL, con=None, client=None,
           max_attempts: int = 2, effort: str = "medium") -> Answer:
    con = con or db.connect()
    client = client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    system = [{"type": "text", "text": system_prompt(con), "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    out = Answer(question)
    for _ in range(max_attempts):
        out.attempts += 1
        msg = client.messages.create(
            model=model, max_tokens=16000, system=system, messages=messages,
            output_config={"effort": effort,
                           "format": {"type": "json_schema", "schema": anthropic.transform_schema(SQLAnswer)}},
        )
        u = msg.usage
        out.input_tokens += (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) \
            + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        out.output_tokens += u.output_tokens or 0
        out.cost_usd += cost_usd(u, model)
        if msg.stop_reason in ("refusal", "max_tokens"):
            out.error = f"stop_reason={msg.stop_reason}"
            return out
        text = next(b.text for b in msg.content if b.type == "text")
        parsed = SQLAnswer.model_validate_json(text)
        out.sql, out.explanation = parsed.sql, parsed.explanation
        out.log.append({"sql": parsed.sql, "explanation": parsed.explanation})
        if parsed.sql is None:
            out.error = "model declined: " + parsed.explanation
            return out
        try:
            out.result = run_sql(con, parsed.sql)
            out.error = None
            return out
        except (duckdb.Error, UnsafeSQL) as e:
            out.error = f"{e.__class__.__name__}: {str(e)[:500]}"
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": f"That query failed with:\n{out.error}\nReturn a corrected query."},
            ]
    return out
