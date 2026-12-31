from pathlib import Path
from time import perf_counter
import json

import pymysql

from dotenv import dotenv_values

from app.core.sql_validator import (
    validate_sql,
    MAX_ROWS
)

ROOT = Path(__file__).resolve().parents[2]

def execute_sql(sql: str) -> dict:

    safe_sql = validate_sql(sql)

    config = dotenv_values(ROOT / ".env")

    connection = pymysql.connect(
        host=config["DB_HOST"],
        port=int(config["DB_PORT"]),
        user=config["DB_USER"],
        password=config["DB_PASSWORD"],
        database=config["DB_NAME"],
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=10,
        read_timeout=10,
        write_timeout=10
    )

    start = perf_counter()

    try:

        with connection.cursor() as cursor:

            cursor.execute(
                "SELECT CURRENT_USER() AS account"
            )

            expected = "bi_agent_reader@127.0.0.1"

            if cursor.fetchone()["account"] != expected:
                raise RuntimeError(
                    "Incorrect database execution identity."
                )

            cursor.execute(
                "SET SESSION max_execution_time = 5000"
            )

            cursor.execute(
                "START TRANSACTION READ ONLY"
            )

            cursor.execute(safe_sql)

            rows = cursor.fetchmany(MAX_ROWS + 1)

            truncated = len(rows) > MAX_ROWS

            rows = rows[:MAX_ROWS]

            columns = [
                field[0]
                for field in cursor.description
            ]

            return {
                "sql": safe_sql,
                "columns": columns,
                "rows": json.loads(
                    json.dumps(rows, default=str)
                ),
                "row_count": len(rows),
                "truncated": truncated,
                "elapsed_ms": round(
                    (perf_counter() - start) * 1000, 2
                )
            }

    finally:
        try:
            connection.rollback()
        finally:
            connection.close()
