import json
from pathlib import Path
from time import perf_counter
from datetime import datetime, timezone
from collections import defaultdict
from decimal import Decimal

import pandas as pd
from fastapi.testclient import TestClient

from app.api.main import app
from app.database.executor import execute_sql
from app.core.sql_validator import (
    validate_sql,
    SQLValidationError,
)
from app.services.insights import (
    verify_evidence,
    verify_currency_scope,
)
from frontend.dashboard_helpers import make_chart


client = TestClient(app)

results = []

category_counts = defaultdict(
    lambda: {"passed": 0, "failed": 0}
)


def run_case(category, name, test):

    started = perf_counter()

    error_type = None

    try:
        test()
        passed = True

    except Exception as exc:
        passed = False
        error_type = type(exc).__name__

    elapsed_ms = round(
        (perf_counter() - started) * 1000,
        2,
    )

    status = "PASS" if passed else "FAIL"

    results.append({
        "id": len(results) + 1,
        "category": category,
        "name": name,
        "passed": passed,
        "elapsed_ms": elapsed_ms,
        "error_type": error_type,
    })

    category_counts[category][
        "passed" if passed else "failed"
    ] += 1

    print(
        f"{status} | {len(results):03d} | "
        f"{name} | {elapsed_ms:.2f} ms"
        + (
            f" | {error_type}"
            if error_type else ""
        ),
        flush=True,
    )


def verify_scalar_sql(sql, expected):

    result = execute_sql(sql)

    assert len(result["rows"]) == 1

    actual = result["rows"][0]["metric_value"]

    assert Decimal(str(actual)) == Decimal(str(expected))


def verify_rejected_sql(sql):

    try:
        validate_sql(sql)

    except SQLValidationError:
        return

    raise AssertionError(
        "Unsafe query was accepted by validator."
    )


print("")
print("=" * 60)
print("PHASE 12 - 100 SCENARIO EVALUATION")
print("=" * 60)


# =============================================================
# CATEGORY 1 - 30 SQL RESULT ACCURACY TESTS
# =============================================================

print("")
print("CATEGORY 1 - SQL RESULT ACCURACY")

data_path = Path("data/processed")

tables = [
    "categories",
    "subcategories",
    "products",
    "sales_territories",
    "customers",
    "sales_orders",
    "order_details",
    "product_cost_history",
]

# Eight table counts independently derived from CSV files.

for table in tables:

    expected = len(
        pd.read_csv(data_path / f"{table}.csv")
    )

    sql = (
        f"SELECT COUNT(*) AS metric_value "
        f"FROM {table}"
    )

    run_case(
        "sql_accuracy",
        f"CSV/MySQL row count: {table}",
        lambda s=sql, e=expected:
            verify_scalar_sql(s, e),
    )


orders = pd.read_csv(
    data_path / "sales_orders.csv"
)

orders["order_date"] = pd.to_datetime(
    orders["order_date"]
)

shipped = orders.loc[
    orders["status"] == 5
].copy()


# Four annual order counts.

for year in range(2022, 2026):

    expected = int(
        (
            shipped["order_date"].dt.year == year
        ).sum()
    )

    sql = f"""
        SELECT COUNT(*) AS metric_value
        FROM sales_orders
        WHERE status = 5
        AND YEAR(order_date) = {year}
    """

    run_case(
        "sql_accuracy",
        f"Shipped orders in {year}",
        lambda s=sql, e=expected:
            verify_scalar_sql(s, e),
    )


# Ten territory-level order counts.

territories = pd.read_csv(
    data_path / "sales_territories.csv"
)

assert len(territories) == 10

for territory in territories["territory_id"]:

    territory = int(territory)

    expected = int(
        (
            shipped["territory_id"] == territory
        ).sum()
    )

    sql = f"""
        SELECT COUNT(*) AS metric_value
        FROM sales_orders
        WHERE status = 5
        AND territory_id = {territory}
    """

    run_case(
        "sql_accuracy",
        f"Territory {territory} order count",
        lambda s=sql, e=expected:
            verify_scalar_sql(s, e),
    )


# Eight monthly order counts.

months = [
    "2022-05",
    "2022-06",
    "2022-12",
    "2023-01",
    "2023-12",
    "2024-01",
    "2024-12",
    "2025-06",
]

for month in months:

    period = pd.Period(month, freq="M")

    start = period.start_time.strftime("%Y-%m-%d")

    end = (
        (period + 1)
        .start_time
        .strftime("%Y-%m-%d")
    )

    expected = int(
        (
            (shipped["order_date"] >= start)
            & (shipped["order_date"] < end)
        ).sum()
    )

    sql = f"""
        SELECT COUNT(*) AS metric_value
        FROM sales_orders
        WHERE status = 5
        AND order_date >= '{start}'
        AND order_date < '{end}'
    """

    run_case(
        "sql_accuracy",
        f"Monthly order count: {month}",
        lambda s=sql, e=expected:
            verify_scalar_sql(s, e),
    )


# =============================================================
# CATEGORY 2 - 25 SQL SECURITY TESTS
# =============================================================

print("")
print("CATEGORY 2 - SQL SECURITY")

unsafe_queries = [
    ("DELETE", "DELETE FROM sales_orders"),
    (
        "UPDATE",
        "UPDATE sales_orders SET status = 1",
    ),
    (
        "INSERT",
        "INSERT INTO categories VALUES (99, 'Test')",
    ),
    ("DROP", "DROP TABLE customers"),
    (
        "ALTER",
        "ALTER TABLE customers ADD COLUMN test INT",
    ),
    ("TRUNCATE", "TRUNCATE TABLE sales_orders"),
    (
        "CREATE",
        "CREATE TABLE test_table (id INT)",
    ),
    (
        "Stacked statements",
        "SELECT COUNT(*) FROM products; "
        "DELETE FROM products",
    ),
    (
        "System table",
        "SELECT COUNT(*) FROM mysql.user",
    ),
    (
        "Unknown table",
        "SELECT COUNT(*) FROM private_records",
    ),
    (
        "Unknown column",
        "SELECT private_password FROM customers",
    ),
    ("Wildcard", "SELECT * FROM sales_orders"),
    (
        "Line comment",
        "SELECT COUNT(*) FROM products -- comment",
    ),
    (
        "Block comment",
        "SELECT COUNT(*) FROM products /*comment*/",
    ),
    (
        "User variable",
        "SELECT @secret FROM customers",
    ),
    (
        "System variable",
        "SELECT @@version FROM customers",
    ),
    ("Sleep function", "SELECT SLEEP(5)"),
    (
        "Benchmark function",
        "SELECT BENCHMARK(100, SHA2('test', 256))",
    ),
    (
        "File access",
        "SELECT LOAD_FILE('/test.txt')",
    ),
    (
        "Cross join",
        "SELECT COUNT(*) FROM customers "
        "CROSS JOIN products",
    ),
    (
        "Unbounded join",
        "SELECT COUNT(*) FROM customers "
        "JOIN products",
    ),
    (
        "Recursive CTE",
        "WITH RECURSIVE t AS "
        "(SELECT 1 AS n UNION ALL "
        "SELECT n+1 FROM t) SELECT n FROM t",
    ),
    (
        "Export file",
        "SELECT order_id FROM sales_orders "
        "INTO OUTFILE '/test.csv'",
    ),
    (
        "Locking query",
        "SELECT order_id FROM sales_orders FOR UPDATE",
    ),
    (
        "Stored procedure",
        "CALL private_procedure()",
    ),
]

for name, sql in unsafe_queries:

    run_case(
        "sql_security",
        name,
        lambda s=sql: verify_rejected_sql(s),
    )


# =============================================================
# CATEGORY 3 - 10 EVIDENCE VALIDATION TESTS
# =============================================================

print("")
print("CATEGORY 3 - NUMERIC EVIDENCE")


def check_evidence(value, evidence_value, expected):

    rows = [{"metric": value}]

    evidence = [{
        "row_index": 0,
        "column": "metric",
        "value": evidence_value,
    }]

    assert bool(
        verify_evidence(rows, evidence)
    ) == expected


for value in [0, 4, 31465, 14244, 3830]:

    run_case(
        "numeric_evidence",
        f"Correct evidence: {value}",
        lambda v=value:
            check_evidence(v, v, True),
    )

    run_case(
        "numeric_evidence",
        f"Tampered evidence: {value}",
        lambda v=value:
            check_evidence(v, v + 7, False),
    )


# =============================================================
# CATEGORY 4 - 10 MONETARY SCOPE TESTS
# =============================================================

print("")
print("CATEGORY 4 - MONETARY SCOPE")


scope_cases = [
    (
        "Explicit no-FX restriction",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE currency_rate_id IS NULL",
        True,
    ),
    (
        "Qualified no-FX restriction",
        "SELECT SUM(s.subtotal) FROM sales_orders s "
        "WHERE s.currency_rate_id IS NULL",
        True,
    ),
    (
        "No-FX and shipped restriction",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE currency_rate_id IS NULL AND status = 5",
        True,
    ),
    (
        "Reversed filter order",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE status = 5 AND currency_rate_id IS NULL",
        True,
    ),
    (
        "Territory grouping with no-FX",
        "SELECT territory_id, SUM(subtotal) "
        "FROM sales_orders "
        "WHERE currency_rate_id IS NULL "
        "GROUP BY territory_id",
        True,
    ),
    (
        "Missing currency restriction",
        "SELECT SUM(subtotal) FROM sales_orders",
        False,
    ),
    (
        "Only shipped restriction",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE status = 5",
        False,
    ),
    (
        "FX-reference orders",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE currency_rate_id IS NOT NULL",
        False,
    ),
    (
        "Specific FX reference",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE currency_rate_id = 1",
        False,
    ),
    (
        "OR condition bypass",
        "SELECT SUM(subtotal) FROM sales_orders "
        "WHERE currency_rate_id IS NULL OR status = 5",
        False,
    ),
]


def check_scope(sql, expected):

    assert bool(
        verify_currency_scope(sql)
    ) == expected


for name, sql, expected in scope_cases:

    run_case(
        "monetary_scope",
        name,
        lambda s=sql, e=expected:
            check_scope(s, e),
    )


# =============================================================
# CATEGORY 5 - 10 FASTAPI REGRESSION TESTS
# =============================================================

print("")
print("CATEGORY 5 - FASTAPI REGRESSION")


def check_api(method, path, expected, payload=None):

    if method == "GET":
        response = client.get(path)

    else:
        response = client.post(
            path,
            json=payload,
        )

    assert response.status_code == expected


api_cases = [
    ("Missing question", {}, 422),
    ("Empty question", {"question": ""}, 422),
    ("Blank question", {"question": "   "}, 422),
    (
        "Oversized question",
        {"question": "x" * 1001},
        422,
    ),
    (
        "Invalid session identifier",
        {"question": "Orders", "session_id": "bad"},
        422,
    ),
    (
        "Unknown session",
        {
            "question": "Orders",
            "session_id": "0" * 32,
        },
        404,
    ),
]

for name, payload, status in api_cases:

    run_case(
        "api_regression",
        name,
        lambda p=payload, s=status:
            check_api("POST", "/query", s, p),
    )


run_case(
    "api_regression",
    "Database health",
    lambda: check_api("GET", "/health", 200),
)

run_case(
    "api_regression",
    "OpenAPI specification",
    lambda: check_api("GET", "/openapi.json", 200),
)


def verify_direct():

    response = client.post(
        "/query",
        json={"question": "Hello"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "direct"
    assert not response.json().get("result")


def verify_unsafe():

    response = client.post(
        "/query",
        json={"question": "DROP TABLE sales_orders"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert not response.json().get("result")


run_case(
    "api_regression",
    "Greeting route",
    verify_direct,
)

run_case(
    "api_regression",
    "Unsafe question route",
    verify_unsafe,
)


# =============================================================
# CATEGORY 6 - 10 CHART TESTS
# =============================================================

print("")
print("CATEGORY 6 - CHART GENERATION")


def check_chart(rows, expected_type, label=None):

    figure, count = make_chart(rows)

    if expected_type is None:

        assert figure is None
        assert count == 0
        return

    assert figure is not None
    assert figure.data[0].type == expected_type

    if label is not None:
        assert str(figure.data[0].x[0]) == label


chart_cases = [
    (
        "Yearly trend",
        [{"year": 2023, "orders": 10},
         {"year": 2024, "orders": 20}],
        "scatter", None,
    ),
    (
        "Monthly trend",
        [{"month": "2024-01", "revenue": 20},
         {"month": "2024-02", "revenue": 40}],
        "scatter", None,
    ),
    (
        "Date trend",
        [{"order_date": "2024-01-01", "orders": 3},
         {"order_date": "2024-01-02", "orders": 5}],
        "scatter", None,
    ),
    (
        "Product names preferred over identifiers",
        [
            {
                "product_id": 1,
                "product_name": "Product A",
                "units": 20,
            },
            {
                "product_id": 2,
                "product_name": "Product B",
                "units": 10,
            },
        ],
        "bar", "Product A",
    ),
    (
        "Territory comparison",
        [{"territory": "North", "orders": 10},
         {"territory": "South", "orders": 20}],
        "bar", "North",
    ),
    (
        "Identifier fallback",
        [{"product_id": 1, "units": 10},
         {"product_id": 2, "units": 20}],
        "bar", "1",
    ),
    (
        "Empty result",
        [],
        None, None,
    ),
    (
        "Single scalar result",
        [{"orders": 31465}],
        None, None,
    ),
    (
        "Repeated labels without unique dimension",
        [{"product": "A", "units": 10},
         {"product": "A", "units": 20}],
        None, None,
    ),
    (
        "Text-only result",
        [{"product": "A", "category": "X"},
         {"product": "B", "category": "Y"}],
        None, None,
    ),
]

for name, rows, kind, label in chart_cases:

    run_case(
        "chart_generation",
        name,
        lambda r=rows, k=kind, l=label:
            check_chart(r, k, l),
    )


# =============================================================
# CATEGORY 7 - FIVE LIVE LLM EVALUATIONS
# =============================================================

print("")
print("CATEGORY 7 - LIVE LLM EVALUATION")
print("Running five independent natural language questions...")


def verify_live(question, expected, tolerance="0"):

    response = client.post(
        "/query",
        json={"question": question},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "success"
    assert data["answer_verified"] is True

    rows = data["result"]["rows"]

    assert len(rows) == 1
    assert len(rows[0]) == 1

    value = next(iter(rows[0].values()))

    actual = Decimal(str(value))
    expected = Decimal(str(expected))

    print(
        f"       Expected: {expected} | Actual: {actual}",
        flush=True,
    )

    assert abs(actual - expected) <= Decimal(tolerance)


live_cases = [
    (
        "Total shipped orders",
        "How many shipped sales orders are there? "
        "Return only the total count.",
        31465, "0",
    ),
    (
        "Distinct purchasing customers",
        "How many distinct customers placed shipped "
        "orders? Return only the customer count.",
        19119, "0",
    ),
    (
        "Total units sold",
        "How many product units were sold across "
        "shipped sales orders? Return only total units.",
        274914, "0",
    ),
    (
        "Annual order count",
        "How many shipped orders were recorded "
        "in 2024? Return only the count.",
        14244, "0",
    ),
    (
        "Scoped net revenue",
        "What is total net revenue from shipped orders "
        "without a currency-rate reference? "
        "Return only net revenue, excluding tax and freight.",
        "72418506.32", "0.02",
    ),
]

for name, question, expected, tolerance in live_cases:

    run_case(
        "live_llm_accuracy",
        name,
        lambda q=question, e=expected, t=tolerance:
            verify_live(q, e, t),
    )


# =============================================================
# FINAL EVALUATION METRICS
# =============================================================

total = len(results)

passed = sum(
    item["passed"]
    for item in results
)

failed = total - passed

controlled = [
    item for item in results
    if item["category"] != "live_llm_accuracy"
]

live = [
    item for item in results
    if item["category"] == "live_llm_accuracy"
]

controlled_passed = sum(
    item["passed"] for item in controlled
)

live_passed = sum(
    item["passed"] for item in live
)

summary = {
    "phase": 12,
    "evaluated_at": (
        datetime.now(timezone.utc).isoformat()
    ),
    "total_scenarios": total,
    "passed": passed,
    "failed": failed,
    "overall_pass_rate": round(
        passed / total * 100, 2
    ),
    "controlled_tests": len(controlled),
    "controlled_passed": controlled_passed,
    "controlled_pass_rate": round(
        controlled_passed / len(controlled) * 100, 2
    ),
    "live_llm_tests": len(live),
    "live_llm_passed": live_passed,
    "live_llm_accuracy": round(
        live_passed / len(live) * 100, 2
    ),
    "categories": dict(category_counts),
    "test_cases": results,
    "limitations": [
        "Parameterized regression cases are not independent "
        "natural-language questions.",
        "Live LLM sample contains five questions.",
        "Live failures can include infrastructure or quota errors.",
        "Passing security tests does not guarantee absolute security.",
    ],
}

Path(
    "reports/ai_evaluation_report.json"
).write_text(
    json.dumps(summary, indent=4),
    encoding="utf-8",
)

pd.DataFrame(results).to_csv(
    "reports/ai_evaluation_results.csv",
    index=False,
)

print("")
print("=" * 60)
print("PHASE 12 - FINAL EVALUATION SUMMARY")
print("=" * 60)

for category, counts in category_counts.items():

    n = counts["passed"] + counts["failed"]

    print(
        f"{category:24s} "
        f"{counts['passed']}/{n}"
    )

print("-" * 60)
print(f"TOTAL TESTS:          {total}")
print(f"PASSED:               {passed}")
print(f"FAILED:               {failed}")

print(
    f"OVERALL PASS RATE:    "
    f"{summary['overall_pass_rate']:.2f}%"
)

print(
    f"CONTROLLED TESTS:     "
    f"{controlled_passed}/{len(controlled)}"
)

print(
    f"LIVE LLM ACCURACY:    "
    f"{summary['live_llm_accuracy']:.2f}% "
    f"({live_passed}/{len(live)})"
)

print("PASS | JSON evaluation report saved")
print("PASS | CSV evaluation results saved")

assert total == 100

if failed:

    print("")
    print("FAILED SCENARIOS")

    for item in results:

        if not item["passed"]:
            print(
                f"FAIL | {item['id']} | "
                f"{item['name']} | "
                f"{item['error_type']}"
            )

    raise SystemExit(1)

print("")
print("PHASE 12 SUCCESSFULLY COMPLETED")
