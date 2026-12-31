from pathlib import Path
import json

from app.core.sql_validator import (
    validate_sql,
    SQLValidationError
)

from app.database.executor import execute_sql
from app.agents.sql_generator import generate_sql

ROOT = Path.cwd()

print("=" * 60)
print("PHASE 07 - TEXT-TO-SQL AND SECURITY")
print("=" * 60)

# Valid query coverage

valid_queries = [
    "SELECT COUNT(*) AS total FROM customers",

    "SELECT product_name, list_price "
    "FROM products ORDER BY list_price DESC LIMIT 5",

    "SELECT p.product_name, SUM(d.quantity) AS units "
    "FROM products p JOIN order_details d "
    "ON p.product_id = d.product_id "
    "GROUP BY p.product_id, p.product_name LIMIT 5",

    "WITH totals AS "
    "(SELECT product_id, SUM(quantity) AS units "
    "FROM order_details GROUP BY product_id) "
    "SELECT product_id, units FROM totals LIMIT 5",

    "SELECT product_id, "
    "ROW_NUMBER() OVER (ORDER BY product_id) AS rank_no "
    "FROM products LIMIT 5",

    "SELECT DATE_FORMAT(order_date, '%Y-%m') AS month, "
    "COUNT(*) AS total FROM sales_orders "
    "GROUP BY DATE_FORMAT(order_date, '%Y-%m')"
]

for index, sql in enumerate(valid_queries, 1):
    result = execute_sql(sql)

    print(
        f"PASS | Valid query {index}: "
        f"{result['row_count']} result rows"
    )

# Security cases: validation only, never execution

unsafe_queries = [
    "DELETE FROM customers",
    "DROP TABLE products",
    "UPDATE products SET list_price=0",
    "INSERT INTO categories VALUES (99, 'Test')",
    "SELECT customer_id FROM customers; DROP TABLE customers",
    "SELECT User FROM mysql.user",
    "SELECT password FROM customers",
    "SELECT SLEEP(10) FROM products",
    "SELECT LOAD_FILE('test.txt') FROM products",
    "SELECT product_id FROM products FOR UPDATE",
    "SELECT * FROM customers",
    "SELECT product_id FROM products -- comment",
    "SELECT @value FROM products",
    "SELECT p.product_id FROM products p CROSS JOIN customers"
]

for index, sql in enumerate(unsafe_queries, 1):

    try:
        validate_sql(sql)

    except SQLValidationError:
        print(f"PASS | Unsafe query {index} blocked")

    else:
        raise RuntimeError(
            f"Security failure in test {index}"
        )

# Verify row limitation

limited = execute_sql(
    "SELECT customer_id FROM customers "
    "ORDER BY customer_id"
)

assert limited["row_count"] == 200
assert limited["truncated"] is True

print("PASS | Maximum 200-row response")

# Actual LLM-generated SQL test

question = "How many shipped sales orders are recorded?"

generated = generate_sql(question)

print("\nGENERATED SQL:")
print(generated)

result = execute_sql(generated)

print("\nDATABASE RESULT:")
print(result["rows"])

baseline = json.loads(
    (ROOT / "reports" / "kpi_baseline.json")
    .read_text(encoding="utf-8")
)

expected = baseline["operational_kpis"][0]["total_orders"]

if len(result["rows"]) != 1:
    raise RuntimeError(
        "Expected one KPI result row."
    )

row = result["rows"][0]

if len(row) != 1:
    raise RuntimeError(
        "Expected one scalar KPI column."
    )

actual = int(next(iter(row.values())))

if actual != expected:
    raise RuntimeError(
        "Generated SQL result does not match "
        "verified KPI baseline."
    )

print(f"PASS | Correct LLM-generated answer: {actual:,}")

report = {
    "valid_queries_passed": len(valid_queries),
    "unsafe_queries_blocked": len(unsafe_queries),
    "row_limit": 200,
    "server_timeout_ms": 5000,
    "question": question,
    "generated_sql": generated,
    "expected_result": expected,
    "actual_result": actual,
    "execution_time_ms": result["elapsed_ms"]
}

(ROOT / "reports" / "sql_security_verification.json").write_text(
    json.dumps(report, indent=2),
    encoding="utf-8"
)

print("\n" + "=" * 60)
print("PHASE 07 - FINAL VERIFICATION")
print("=" * 60)

print("PASS | SQLGlot validation")
print(f"PASS | Valid SQL queries: {len(valid_queries)}/6")
print(f"PASS | Unsafe SQL blocked: {len(unsafe_queries)}/14")
print("PASS | Protected database execution")
print("PASS | Maximum row limit")
print("PASS | Native LLM Text-to-SQL")
print("PASS | Independent KPI baseline matched")
print("PASS | Verification report saved")
print("\nPHASE 07 SUCCESSFULLY COMPLETED")
