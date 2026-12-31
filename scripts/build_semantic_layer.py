from pathlib import Path
from decimal import Decimal
import csv
import json

import pymysql
from dotenv import dotenv_values

ROOT = Path.cwd()
CONFIG = dotenv_values(ROOT / ".env")
DATA = ROOT / "data" / "processed"

manifest = json.loads(
    (ROOT / "reports" / "dataset_manifest.json")
    .read_text(encoding="utf-8")
)

print("=" * 60)
print("PHASE 05 - BUSINESS KPIS AND SEMANTIC LAYER")
print("=" * 60)

# BUSINESS QUERY CATALOG

QUERIES = {
    "dataset_period": """
        SELECT MIN(order_date) AS start_date,
               MAX(order_date) AS end_date
        FROM sales_orders
    """,

    "order_status_distribution": """
        SELECT status, COUNT(*) AS order_count
        FROM sales_orders
        GROUP BY status
        ORDER BY status
    """,

    "operational_kpis": """
        SELECT
            COUNT(DISTINCT o.order_id) AS total_orders,
            COUNT(DISTINCT o.customer_id) AS total_customers,
            SUM(d.quantity) AS total_units_sold
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
    """,

    "currency_scope": """
        SELECT
            COUNT(*) AS shipped_orders,
            SUM(currency_rate_id IS NULL) AS no_fx_orders,
            SUM(currency_rate_id IS NOT NULL) AS fx_orders
        FROM sales_orders
        WHERE status = 5
    """,

    "monetary_kpis": """
        SELECT
            COUNT(DISTINCT o.order_id) AS scoped_orders,
            ROUND(SUM(
                d.quantity * d.unit_price *
                (1 - d.unit_price_discount)
            ), 2) AS net_revenue,
            ROUND(
                SUM(
                    d.quantity * d.unit_price *
                    (1 - d.unit_price_discount)
                ) / NULLIF(COUNT(DISTINCT o.order_id), 0),
                2
            ) AS average_order_value
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
          AND o.currency_rate_id IS NULL
    """,

    "monthly_revenue": """
        SELECT
            DATE_FORMAT(o.order_date, '%Y-%m') AS month,
            ROUND(SUM(
                d.quantity * d.unit_price *
                (1 - d.unit_price_discount)
            ), 2) AS net_revenue
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
          AND o.currency_rate_id IS NULL
        GROUP BY DATE_FORMAT(o.order_date, '%Y-%m')
        ORDER BY month
    """,

    "top_products": """
        SELECT
            p.product_id,
            p.product_name,
            SUM(d.quantity) AS units_sold
        FROM order_details d
        JOIN products p
            ON d.product_id = p.product_id
        JOIN sales_orders o
            ON d.order_id = o.order_id
        WHERE o.status = 5
        GROUP BY p.product_id, p.product_name
        ORDER BY units_sold DESC, p.product_id
        LIMIT 10
    """,

    "territory_performance": """
        SELECT
            COALESCE(t.territory_name, 'Unknown') AS territory,
            COUNT(DISTINCT o.order_id) AS total_orders,
            SUM(d.quantity) AS units_sold
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        LEFT JOIN sales_territories t
            ON o.territory_id = t.territory_id
        WHERE o.status = 5
        GROUP BY t.territory_id, t.territory_name
        ORDER BY units_sold DESC
    """,

    "top_customers_no_fx": """
        SELECT
            o.customer_id,
            ROUND(SUM(
                d.quantity * d.unit_price *
                (1 - d.unit_price_discount)
            ), 2) AS historical_revenue
        FROM sales_orders o
        JOIN order_details d
            ON o.order_id = d.order_id
        WHERE o.status = 5
          AND o.currency_rate_id IS NULL
        GROUP BY o.customer_id
        ORDER BY historical_revenue DESC, o.customer_id
        LIMIT 10
    """,

    "subtotal_reconciliation": """
        WITH detail_totals AS (
            SELECT
                order_id,
                SUM(
                    quantity * unit_price *
                    (1 - unit_price_discount)
                ) AS detail_total
            FROM order_details
            GROUP BY order_id
        )
        SELECT
            COUNT(*) AS compared_orders,
            SUM(dt.order_id IS NULL) AS missing_detail_orders,
            SUM(
                ABS(o.subtotal - dt.detail_total) > 0.01
            ) AS mismatched_orders,
            MAX(
                ABS(o.subtotal - dt.detail_total)
            ) AS maximum_difference
        FROM sales_orders o
        LEFT JOIN detail_totals dt
            ON o.order_id = dt.order_id
    """,

    "historical_cost_coverage": """
        WITH line_cost AS (
            SELECT
                d.order_id,
                d.order_detail_id,
                d.quantity,
                d.quantity * d.unit_price *
                    (1 - d.unit_price_discount) AS revenue,
                COUNT(h.product_id) AS cost_matches,
                MAX(h.standard_cost) AS historical_unit_cost
            FROM order_details d
            JOIN sales_orders o
                ON d.order_id = o.order_id
            LEFT JOIN product_cost_history h
                ON d.product_id = h.product_id
                AND o.order_date >= h.start_date
                AND (
                    h.end_date IS NULL
                    OR o.order_date <= h.end_date
                )
            WHERE o.status = 5
              AND o.currency_rate_id IS NULL
            GROUP BY
                d.order_id,
                d.order_detail_id,
                d.quantity,
                d.unit_price,
                d.unit_price_discount
        )
        SELECT
            COUNT(*) AS total_lines,
            SUM(cost_matches = 1) AS covered_lines,
            SUM(cost_matches = 0) AS missing_cost_lines,
            SUM(cost_matches > 1) AS ambiguous_cost_lines,
            ROUND(
                100 * SUM(cost_matches = 1)
                / NULLIF(COUNT(*), 0), 2
            ) AS cost_coverage_pct,
            ROUND(SUM(
                CASE WHEN cost_matches = 1
                THEN revenue END
            ), 2) AS covered_revenue,
            ROUND(SUM(
                CASE WHEN cost_matches = 1
                THEN quantity * historical_unit_cost END
            ), 2) AS estimated_cost,
            ROUND(SUM(
                CASE WHEN cost_matches = 1
                THEN revenue - quantity * historical_unit_cost END
            ), 2) AS estimated_covered_gross_profit
        FROM line_cost
    """
}

# READ-ONLY MYSQL CONNECTION

connection = pymysql.connect(
    host=CONFIG["DB_HOST"],
    port=int(CONFIG["DB_PORT"]),
    user=CONFIG["DB_USER"],
    password=CONFIG["DB_PASSWORD"],
    database=CONFIG["DB_NAME"],
    cursorclass=pymysql.cursors.DictCursor,
    autocommit=True,
    connect_timeout=10
)

results = {}

try:
    with connection.cursor() as cursor:

        cursor.execute("SELECT CURRENT_USER() AS account")

        print(
            "PASS | Connected as:",
            cursor.fetchone()["account"]
        )

        # Verify the actual database columns

        for table, metadata in manifest["tables"].items():

            cursor.execute(f"SHOW COLUMNS FROM `{table}`")

            actual_columns = [
                row["Field"] for row in cursor.fetchall()
            ]

            if set(actual_columns) != set(metadata["columns"]):
                raise ValueError(
                    f"Schema mismatch: {table}"
                )

        print("PASS | Database schema verified")

        # Execute all reference KPI queries

        for name, query in QUERIES.items():

            cursor.execute(query)
            results[name] = cursor.fetchall()

            print(
                f"PASS | {name}: "
                f"{len(results[name])} result rows"
            )

finally:
    connection.close()

# INDEPENDENT CSV VALIDATION

orders = {}

with (DATA / "sales_orders.csv").open(
    newline="", encoding="utf-8-sig"
) as file:

    for row in csv.DictReader(file):
        if row["status"] == "5":
            orders[row["order_id"]] = row

order_ids = set()
customer_ids = set()
no_fx_orders = set()

units = 0
revenue = Decimal("0")

with (DATA / "order_details.csv").open(
    newline="", encoding="utf-8-sig"
) as file:

    for row in csv.DictReader(file):

        order = orders.get(row["order_id"])

        if order is None:
            continue

        order_ids.add(row["order_id"])
        customer_ids.add(order["customer_id"])

        quantity = int(row["quantity"])
        units += quantity

        if not order["currency_rate_id"]:

            no_fx_orders.add(row["order_id"])

            revenue += (
                quantity
                * Decimal(row["unit_price"])
                * (
                    Decimal("1")
                    - Decimal(row["unit_price_discount"])
                )
            )

operational = results["operational_kpis"][0]
monetary = results["monetary_kpis"][0]

assert operational["total_orders"] == len(order_ids)
assert operational["total_customers"] == len(customer_ids)
assert int(operational["total_units_sold"]) == units

print("PASS | Independent order count validation")
print("PASS | Independent customer count validation")
print("PASS | Independent units validation")

assert monetary["scoped_orders"] == len(no_fx_orders)

if monetary["net_revenue"] is None:
    raise ValueError("No eligible monetary data.")

assert abs(
    Decimal(monetary["net_revenue"]) - revenue
) <= Decimal("0.01")

print("PASS | Independent revenue validation")

cost = results["historical_cost_coverage"][0]

if cost["ambiguous_cost_lines"]:
    raise ValueError(
        "Overlapping historical costs detected."
    )

print("PASS | Historical cost uniqueness")

# CREATE MACHINE-READABLE SEMANTIC LAYER

semantics = {
    "domain": "AdventureWorks bicycle business",
    "dialect": "mysql",
    "database": "adventureworks_bi",
    "tables": {
        name: metadata["columns"]
        for name, metadata in manifest["tables"].items()
    },

    "approved_joins": [
        ["subcategories.category_id",
         "categories.category_id"],

        ["products.subcategory_id",
         "subcategories.subcategory_id"],

        ["customers.territory_id",
         "sales_territories.territory_id"],

        ["sales_orders.customer_id",
         "customers.customer_id"],

        ["sales_orders.territory_id",
         "sales_territories.territory_id"],

        ["order_details.order_id",
         "sales_orders.order_id"],

        ["order_details.product_id",
         "products.product_id"],

        ["product_cost_history.product_id",
         "products.product_id"]
    ],

    "business_rules": [
        "Use shipped orders (status=5) by default.",

        "Revenue equals quantity times unit_price "
        "times (1 - unit_price_discount).",

        "Exclude freight and tax from net revenue.",

        "Monetary KPIs are initially restricted to "
        "orders where currency_rate_id IS NULL.",

        "Clearly state the monetary scope. Do not call "
        "these results worldwide revenue.",

        "Do not invent a currency symbol or exchange rate.",

        "Use DISTINCT when counting orders and customers "
        "after joining order details.",

        "Do not sum order header amounts after joining "
        "multiple order details without pre-aggregation.",

        "Historical cost must match the order date.",

        "Missing historical costs must not be "
        "replaced by current product costs.",

        "Gross profit estimates apply only to lines "
        "with exactly one matching historical cost.",

        "Do not describe historical customer revenue "
        "as predicted customer lifetime value.",

        "Clarify relative date questions using the "
        "available dataset period."
    ],

    "dataset_period": results["dataset_period"][0],

    "reference_queries": QUERIES
}

semantic_path = ROOT / "app" / "core" / "business_semantics.json"

semantic_path.write_text(
    json.dumps(semantics, indent=2, default=str),
    encoding="utf-8"
)

# SAVE SQL REFERENCE QUERIES

sql_path = ROOT / "sql" / "02_business_kpis.sql"

sql_path.write_text(
    "\n\n".join(
        f"-- {name}\n{query.strip()};"
        for name, query in QUERIES.items()
    ) + "\n",
    encoding="utf-8"
)

# SAVE VERIFIED KPI BASELINE

baseline_path = ROOT / "reports" / "kpi_baseline.json"

baseline_path.write_text(
    json.dumps(results, indent=2, default=str),
    encoding="utf-8"
)

# FINAL BUSINESS KPI SUMMARY

print("\n" + "=" * 60)
print("PHASE 05 - VERIFIED BUSINESS KPI SUMMARY")
print("=" * 60)

for name, values in operational.items():
    print(f"{name}: {values}")

print("\nMONETARY KPIS - NO FX REFERENCE ORDERS")

for name, values in monetary.items():
    print(f"{name}: {values}")

print("\nCURRENCY SCOPE")

for name, values in results["currency_scope"][0].items():
    print(f"{name}: {values}")

print("\nHISTORICAL COST COVERAGE")

for name, values in cost.items():
    print(f"{name}: {values}")

print("\nSUBTOTAL RECONCILIATION")

for name, values in results[
    "subtotal_reconciliation"
][0].items():
    print(f"{name}: {values}")

print("\n" + "=" * 60)
print("PASS | Semantic layer created")
print("PASS | Approved join relationships documented")
print("PASS | 11 reference SQL queries executed")
print("PASS | Independent CSV verification")
print("PASS | KPI baseline saved")
print("PASS | No database modifications")
print("\nPHASE 05 SUCCESSFULLY COMPLETED")
