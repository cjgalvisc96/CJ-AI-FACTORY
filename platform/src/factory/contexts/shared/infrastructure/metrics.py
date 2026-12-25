"""Token and stage metrics: kept per use case in Aurora PostgreSQL, where budgets and the
per-request figures are read from, and emitted as OpenTelemetry measurements for dashboards."""

from datetime import UTC, datetime
from typing import Any, LiteralString

import psycopg

from factory.contexts.shared.infrastructure import meters

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    id text PRIMARY KEY, name text NOT NULL, daily_token_budget bigint, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS token_usage (
    id bigserial PRIMARY KEY, use_case_id text NOT NULL, stage text NOT NULL, model text NOT NULL,
    tokens_in integer NOT NULL, tokens_out integer NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS token_usage_use_case ON token_usage (use_case_id);
CREATE INDEX IF NOT EXISTS token_usage_at ON token_usage (at);
CREATE TABLE IF NOT EXISTS stage_metrics (
    id bigserial PRIMARY KEY, use_case_id text NOT NULL, stage text NOT NULL, outcome text NOT NULL,
    seconds double precision NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS eval_results (
    id bigserial PRIMARY KEY, suite text NOT NULL, case_id text NOT NULL, passed boolean NOT NULL,
    score double precision, detail jsonb, model text, at timestamptz NOT NULL DEFAULT now());
"""


class PostgresMetrics:
    def __init__(
        self, credentials: dict[str, Any], prices: dict[str, dict[str, float]] | None = None
    ) -> None:
        self._prices = prices or {}
        self._dsn = (
            f"host={credentials['host']} port={credentials['port']} dbname={credentials['dbname']} "
            f"user={credentials['username']} password={credentials['password']} connect_timeout=5"
        )

    def migrate(self, tenant_id: str) -> None:
        with psycopg.connect(self._dsn) as connection:
            connection.execute(SCHEMA)
            connection.execute(
                "INSERT INTO tenants (id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (tenant_id, tenant_id),
            )

    def record_tokens(
        self, use_case_id: str, stage: str, model: str, tokens_in: int, tokens_out: int
    ) -> None:
        self._execute(
            "INSERT INTO token_usage (use_case_id, stage, model, tokens_in, tokens_out) VALUES (%s, %s, %s, %s, %s)",
            (use_case_id, stage, model, tokens_in, tokens_out),
        )
        price = self._prices.get(model)
        cost = (tokens_in * price["input"] + tokens_out * price["output"]) / 1e6 if price else None
        meters.tokens(stage, model, tokens_in, tokens_out, cost)

    def record_stage(self, use_case_id: str, stage: str, outcome: str, seconds: float) -> None:
        self._execute(
            "INSERT INTO stage_metrics (use_case_id, stage, outcome, seconds) VALUES (%s, %s, %s, %s)",
            (use_case_id, stage, outcome, seconds),
        )
        meters.stage(stage, outcome, seconds)

    def spend(self, use_case_id: str) -> list[tuple[str, int, int]]:
        with psycopg.connect(self._dsn) as connection:
            rows = connection.execute(
                "SELECT model, SUM(tokens_in), SUM(tokens_out) FROM token_usage WHERE use_case_id = %s GROUP BY model",
                (use_case_id,),
            ).fetchall()
        return [(r[0], int(r[1]), int(r[2])) for r in rows]

    def tokens_used(self, use_case_id: str | None = None) -> int:
        with psycopg.connect(self._dsn) as connection:
            if use_case_id:
                row = connection.execute(
                    "SELECT COALESCE(SUM(tokens_in + tokens_out), 0) FROM token_usage WHERE use_case_id = %s",
                    (use_case_id,),
                ).fetchone()
            else:
                midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
                row = connection.execute(
                    "SELECT COALESCE(SUM(tokens_in + tokens_out), 0) FROM token_usage WHERE at >= %s",
                    (midnight,),
                ).fetchone()
        return int(row[0]) if row else 0

    def token_totals(self) -> list[dict[str, Any]]:
        with psycopg.connect(self._dsn) as connection:
            rows = connection.execute(
                "SELECT stage, model, SUM(tokens_in), SUM(tokens_out), COUNT(*) FROM token_usage GROUP BY stage, model ORDER BY stage"
            ).fetchall()
        return [
            {
                "stage": r[0],
                "model": r[1],
                "tokensIn": int(r[2]),
                "tokensOut": int(r[3]),
                "calls": int(r[4]),
            }
            for r in rows
        ]

    def usage_by_request(self) -> list[dict[str, Any]]:
        with psycopg.connect(self._dsn) as connection:
            rows = connection.execute(
                "SELECT use_case_id, model, SUM(tokens_in), SUM(tokens_out), COUNT(*) FROM token_usage GROUP BY use_case_id, model"
            ).fetchall()
        return [
            {
                "useCaseId": r[0],
                "model": r[1],
                "tokensIn": int(r[2]),
                "tokensOut": int(r[3]),
                "calls": int(r[4]),
            }
            for r in rows
        ]

    def _execute(self, statement: LiteralString, parameters: tuple[Any, ...]) -> None:
        with psycopg.connect(self._dsn) as connection:
            connection.execute(statement, parameters)
