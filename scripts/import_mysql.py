from pathlib import Path
from getpass import getpass
import csv
import hashlib
import json
import secrets

import pymysql

ROOT = Path.cwd()
DATA = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"
SQL = ROOT / "sql"

DB = "adventureworks_bi"
HOST = "127.0.0.1"
USER = "bi_agent_reader"

manifest = json.loads(
    (REPORTS / "dataset_manifest.json").read_text(
        encoding="utf-8-sig"
    )
)

EXPECTED = {
    "categories": 4,
    "subcategories": 37,
    "products": 504,
    "sales_territories": 10,
    "customers": 19820,
    "sales_orders": 31465,
    "order_details": 121317,
    "product_cost_history": 395
}

print("=" * 60)
print("PHASE 04 - MYSQL DATABASE INTEGRATION")
print("=" * 60)

# STEP 1 - DATA INTEGRITY

for table, count in EXPECTED.items():
    path = DATA / f"{table}.csv"

    digest = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()

    if digest != manifest["tables"][table]["sha256"]:
        raise ValueError(f"Checksum mismatch: {table}")

    if count != manifest["tables"][table]["row_count"]:
        raise ValueError(f"Manifest mismatch: {table}")

    print(f"PASS | Dataset integrity: {table}")

if (ROOT / ".env").exists():
    raise RuntimeError(
        "Existing .env detected. No credentials overwritten."
    )

# STEP 2 - MYSQL CONNECTION

print("\nEnter your existing MySQL credentials.")

admin_user = input(
    "MySQL username [root]: "
).strip() or "root"

admin_password = getpass("MySQL password: ")

connection = pymysql.connect(
    host=HOST,
    port=3306,
    user=admin_user,
    password=admin_password,
    charset="utf8mb4",
    autocommit=True,
    connect_timeout=10
)

password = secrets.token_urlsafe(32)

DDL = {}

DDL["categories"] = """
CREATE TABLE categories (
    category_id INT PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL
) ENGINE=InnoDB
"""

DDL["subcategories"] = """
CREATE TABLE subcategories (
    subcategory_id INT PRIMARY KEY,
    category_id INT NOT NULL,
    subcategory_name VARCHAR(100) NOT NULL,
    FOREIGN KEY (category_id)
        REFERENCES categories(category_id)
) ENGINE=InnoDB
"""

DDL["products"] = """
CREATE TABLE products (
    product_id INT PRIMARY KEY,
    product_name VARCHAR(150) NOT NULL,
    product_number VARCHAR(50) NOT NULL,
    subcategory_id INT NULL,
    standard_cost DECIMAL(19,4) NOT NULL,
    list_price DECIMAL(19,4) NOT NULL,
    FOREIGN KEY (subcategory_id)
        REFERENCES subcategories(subcategory_id)
) ENGINE=InnoDB
"""

DDL["sales_territories"] = """
CREATE TABLE sales_territories (
    territory_id INT PRIMARY KEY,
    territory_name VARCHAR(100) NOT NULL,
    country_code VARCHAR(10) NOT NULL,
    territory_group VARCHAR(100) NOT NULL
) ENGINE=InnoDB
"""

DDL["customers"] = """
CREATE TABLE customers (
    customer_id INT PRIMARY KEY,
    territory_id INT NULL,
    FOREIGN KEY (territory_id)
        REFERENCES sales_territories(territory_id)
) ENGINE=InnoDB
"""

DDL["sales_orders"] = """
CREATE TABLE sales_orders (
    order_id INT PRIMARY KEY,
    order_date DATETIME(3) NOT NULL,
    due_date DATETIME(3) NOT NULL,
    ship_date DATETIME(3) NULL,
    status TINYINT NOT NULL,
    online_order_flag BOOLEAN NOT NULL,
    customer_id INT NOT NULL,
    territory_id INT NULL,
    currency_rate_id INT NULL,
    subtotal DECIMAL(19,4) NOT NULL,
    tax_amount DECIMAL(19,4) NOT NULL,
    freight DECIMAL(19,4) NOT NULL,
    FOREIGN KEY (customer_id)
        REFERENCES customers(customer_id),
    FOREIGN KEY (territory_id)
        REFERENCES sales_territories(territory_id),
    INDEX idx_order_date (order_date)
) ENGINE=InnoDB
"""

DDL["order_details"] = """
CREATE TABLE order_details (
    order_id INT NOT NULL,
    order_detail_id INT NOT NULL,
    quantity INT NOT NULL,
    product_id INT NOT NULL,
    unit_price DECIMAL(19,4) NOT NULL,
    unit_price_discount DECIMAL(12,8) NOT NULL,
    PRIMARY KEY (order_id, order_detail_id),
    FOREIGN KEY (order_id)
        REFERENCES sales_orders(order_id),
    FOREIGN KEY (product_id)
        REFERENCES products(product_id)
) ENGINE=InnoDB
"""

DDL["product_cost_history"] = """
CREATE TABLE product_cost_history (
    product_id INT NOT NULL,
    start_date DATETIME(3) NOT NULL,
    end_date DATETIME(3) NULL,
    standard_cost DECIMAL(19,4) NOT NULL,
    PRIMARY KEY (product_id, start_date),
    FOREIGN KEY (product_id)
        REFERENCES products(product_id)
) ENGINE=InnoDB
"""

try:
    with connection.cursor() as cursor:
        cursor.execute("SELECT VERSION()")
        print(f"PASS | MySQL version: {cursor.fetchone()[0]}")

        # Protect all existing databases and accounts

        cursor.execute(
            "SELECT SCHEMA_NAME "
            "FROM information_schema.SCHEMATA "
            "WHERE SCHEMA_NAME=%s",
            (DB,)
        )

        if cursor.fetchone():
            raise RuntimeError(
                "Database already exists. "
                "No existing database modified."
            )

        cursor.execute(
            "SELECT User FROM mysql.user WHERE User=%s",
            (USER,)
        )

        if cursor.fetchone():
            raise RuntimeError(
                "Reader account already exists. "
                "No existing account modified."
            )

        # STEP 3 - CREATE DATABASE AND TABLES

        cursor.execute(
            f"CREATE DATABASE `{DB}` "
            "CHARACTER SET utf8mb4"
        )

        cursor.execute(f"USE `{DB}`")

        print(f"PASS | Database created: {DB}")

        for table, statement in DDL.items():
            cursor.execute(statement)
            print(f"PASS | Created table: {table}")

        SQL.mkdir(exist_ok=True)

        schema_text = (
            f"CREATE DATABASE `{DB}` CHARACTER SET utf8mb4;\n"
            f"USE `{DB}`;\n\n"
            + ";\n\n".join(
                statement.strip()
                for statement in DDL.values()
            )
            + ";\n"
        )

        (SQL / "01_schema.sql").write_text(
            schema_text,
            encoding="utf-8"
        )

        # STEP 4 - TRANSACTIONAL DATA IMPORT

        connection.autocommit(False)

        try:
            for table, expected_count in EXPECTED.items():

                path = DATA / f"{table}.csv"

                with path.open(
                    newline="",
                    encoding="utf-8-sig"
                ) as file:

                    reader = csv.DictReader(file)
                    columns = reader.fieldnames

                    quoted = ", ".join(
                        f"`{column}`" for column in columns
                    )

                    placeholders = ", ".join(
                        ["%s"] * len(columns)
                    )

                    query = (
                        f"INSERT INTO `{table}` "
                        f"({quoted}) VALUES ({placeholders})"
                    )

                    batch = []
                    imported = 0

                    for row in reader:
                        batch.append(tuple(
                            None if row[column] == ""
                            else row[column]
                            for column in columns
                        ))

                        if len(batch) >= 1000:
                            cursor.executemany(query, batch)
                            imported += len(batch)
                            batch.clear()

                    if batch:
                        cursor.executemany(query, batch)
                        imported += len(batch)

                    if imported != expected_count:
                        raise ValueError(
                            f"Import count mismatch: {table}"
                        )

                    cursor.execute(
                        f"SELECT COUNT(*) FROM `{table}`"
                    )

                    actual = cursor.fetchone()[0]

                    if actual != expected_count:
                        raise ValueError(
                            f"SQL count mismatch: {table}"
                        )

                    print(
                        f"PASS | Imported {table}: "
                        f"{actual:,} rows"
                    )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.autocommit(True)

        # STEP 5 - CREATE READ-ONLY AI ACCOUNT

        cursor.execute(
            "CREATE USER "
            "'bi_agent_reader'@'127.0.0.1' "
            "IDENTIFIED BY %s",
            (password,)
        )

        for table in EXPECTED:
            cursor.execute(
                f"GRANT SELECT ON `{DB}`.`{table}` "
                "TO 'bi_agent_reader'@'127.0.0.1'"
            )

        print("PASS | Read-only agent account created")

        # Save only agent credentials, never root credentials

        env_content = (
            "GROQ_API_KEY=\n"
            "LLM_MODEL=openai/gpt-oss-120b\n\n"
            f"DB_HOST={HOST}\n"
            "DB_PORT=3306\n"
            f"DB_NAME={DB}\n"
            f"DB_USER={USER}\n"
            f"DB_PASSWORD={password}\n"
        )

        with (ROOT / ".env").open(
            "x", encoding="utf-8"
        ) as file:
            file.write(env_content)

        print("PASS | Agent configuration saved locally")

    # STEP 6 - INDEPENDENT READ-ONLY VERIFICATION

    reader_connection = pymysql.connect(
        host=HOST,
        port=3306,
        user=USER,
        password=password,
        database=DB,
        charset="utf8mb4",
        autocommit=True
    )

    verified_counts = {}

    try:
        with reader_connection.cursor() as cursor:

            cursor.execute("SELECT CURRENT_USER()")
            actual_user = cursor.fetchone()[0]

            if actual_user != f"{USER}@{HOST}":
                raise RuntimeError(
                    "Unexpected database account."
                )

            print("PASS | Correct agent identity verified")

            for table, expected in EXPECTED.items():

                cursor.execute(
                    f"SELECT COUNT(*) FROM `{table}`"
                )

                actual = cursor.fetchone()[0]

                if actual != expected:
                    raise ValueError(
                        f"Reader count mismatch: {table}"
                    )

                verified_counts[table] = actual

            # No rows can be changed, even if permission
            # configuration is unexpectedly incorrect.

            try:
                cursor.execute(
                    "UPDATE categories "
                    "SET category_name=category_name "
                    "WHERE 1=0"
                )
            except pymysql.MySQLError as error:
                if error.args[0] not in (1142, 1143):
                    raise

                print("PASS | UPDATE permission denied")
            else:
                raise RuntimeError(
                    "SECURITY FAIL: UPDATE was permitted."
                )

            try:
                cursor.execute(
                    "DELETE FROM categories WHERE 1=0"
                )
            except pymysql.MySQLError as error:
                if error.args[0] not in (1142, 1143):
                    raise

                print("PASS | DELETE permission denied")
            else:
                raise RuntimeError(
                    "SECURITY FAIL: DELETE was permitted."
                )

            cursor.execute(
                "SELECT MIN(order_date), MAX(order_date) "
                "FROM sales_orders"
            )

            date_start, date_end = cursor.fetchone()

    finally:
        reader_connection.close()

    report = {
        "database": DB,
        "table_counts": verified_counts,
        "total_rows": sum(verified_counts.values()),
        "read_only_account": USER,
        "update_blocked": True,
        "delete_blocked": True,
        "order_start": str(date_start),
        "order_end": str(date_end)
    }

    (REPORTS / "mysql_verification.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    print("\n" + "=" * 60)
    print("PHASE 04 - FINAL VERIFICATION")
    print("=" * 60)

    for table, count in verified_counts.items():
        print(f"PASS | {table:<24} {count:>10,}")

    print("-" * 60)
    print(f"TOTAL TABLES: {len(verified_counts)}/8")
    print(f"TOTAL MYSQL ROWS: {sum(verified_counts.values()):,}")
    print(f"ORDER START: {date_start}")
    print(f"ORDER END: {date_end}")
    print("PASS | Independent read-only connection")
    print("PASS | UPDATE and DELETE permissions blocked")
    print("PASS | Verification report saved")
    print("\nPHASE 04 SUCCESSFULLY COMPLETED")

finally:
    connection.close()
