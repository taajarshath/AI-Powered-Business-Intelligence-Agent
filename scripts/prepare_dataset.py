from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile
from datetime import datetime
from decimal import Decimal
import csv
import hashlib
import json
import re
import shutil

ROOT = Path.cwd()
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"

for folder in (RAW, PROCESSED, REPORTS):
    folder.mkdir(parents=True, exist_ok=True)

URL = (
    "https://github.com/microsoft/sql-server-samples/"
    "releases/download/adventureworks/"
    "AdventureWorks-oltp-install-script.zip"
)

ARCHIVE = RAW / "AdventureWorks-oltp-install-script.zip"

print("=" * 60)
print("PHASE 03 - ADVENTUREWORKS DATA PREPARATION")
print("=" * 60)

# STEP 1 - DOWNLOAD

if not ARCHIVE.exists():
    print("\nDownloading Microsoft AdventureWorks...")

    part = ARCHIVE.with_suffix(".zip.part")

    try:
        request = Request(
            URL,
            headers={"User-Agent": "BI-Agent-Portfolio"}
        )

        with urlopen(request, timeout=120) as source:
            with part.open("wb") as target:
                shutil.copyfileobj(source, target)

        with ZipFile(part) as archive:
            if not archive.namelist():
                raise ValueError("Downloaded archive is empty.")

        part.replace(ARCHIVE)

    finally:
        if part.exists():
            part.unlink()

print("PASS | Official dataset archive available")
print(f"Archive size: {ARCHIVE.stat().st_size / 1024**2:.2f} MB")

# STEP 2 - SOURCE FILE INVENTORY

TABLES = {
    "ProductCategory": (
        "categories",
        {
            "category_id": "ProductCategoryID",
            "category_name": "Name"
        }
    ),
    "ProductSubcategory": (
        "subcategories",
        {
            "subcategory_id": "ProductSubcategoryID",
            "category_id": "ProductCategoryID",
            "subcategory_name": "Name"
        }
    ),
    "Product": (
        "products",
        {
            "product_id": "ProductID",
            "product_name": "Name",
            "product_number": "ProductNumber",
            "subcategory_id": "ProductSubcategoryID",
            "standard_cost": "StandardCost",
            "list_price": "ListPrice"
        }
    ),
    "SalesTerritory": (
        "sales_territories",
        {
            "territory_id": "TerritoryID",
            "territory_name": "Name",
            "country_code": "CountryRegionCode",
            "territory_group": "Group"
        }
    ),
    "Customer": (
        "customers",
        {
            "customer_id": "CustomerID",
            "territory_id": "TerritoryID"
        }
    ),
    "SalesOrderHeader": (
        "sales_orders",
        {
            "order_id": "SalesOrderID",
            "order_date": "OrderDate",
            "due_date": "DueDate",
            "ship_date": "ShipDate",
            "status": "Status",
            "online_order_flag": "OnlineOrderFlag",
            "customer_id": "CustomerID",
            "territory_id": "TerritoryID",
            "currency_rate_id": "CurrencyRateID",
            "subtotal": "SubTotal",
            "tax_amount": "TaxAmt",
            "freight": "Freight"
        }
    ),
    "SalesOrderDetail": (
        "order_details",
        {
            "order_id": "SalesOrderID",
            "order_detail_id": "SalesOrderDetailID",
            "quantity": "OrderQty",
            "product_id": "ProductID",
            "unit_price": "UnitPrice",
            "unit_price_discount": "UnitPriceDiscount"
        }
    ),
    "ProductCostHistory": (
        "product_cost_history",
        {
            "product_id": "ProductID",
            "start_date": "StartDate",
            "end_date": "EndDate",
            "standard_cost": "StandardCost"
        }
    )
}

required = ["instawdb.sql"]

required.extend(
    f"{name}.csv" for name in TABLES
)

with ZipFile(ARCHIVE) as archive:
    inventory = {}

    for item in archive.namelist():
        name = Path(item).name.lower()

        if name:
            inventory.setdefault(name, []).append(item)

    for name in required:
        matches = inventory.get(name.lower(), [])

        if len(matches) != 1:
            raise ValueError(
                f"Expected one source file: {name}; "
                f"found {len(matches)}"
            )

        destination = RAW / name
        source_data = archive.read(matches[0])

        if destination.exists():
            if destination.read_bytes() != source_data:
                raise ValueError(
                    f"Existing raw file differs: {name}"
                )
        else:
            destination.write_bytes(source_data)

        print(f"PASS | Source file: {name}")

# STEP 3 - SOURCE SCHEMA MAPPING

def read_source(path):
    contents = path.read_bytes()

    if contents.startswith((b"\xff\xfe", b"\xfe\xff")):
        return contents.decode("utf-16")

    try:
        return contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contents.decode("cp1252")

schema = read_source(RAW / "instawdb.sql")

def get_columns(table):
    pattern = (
        r"CREATE\s+TABLE\s+"
        r"\[[^\]]+\]\.\[" + re.escape(table) + r"\]\s*\("
    )

    match = re.search(pattern, schema, re.IGNORECASE)

    if match is None:
        raise ValueError(f"Schema not found: {table}")

    remaining = schema[match.end():]

    end = re.search(
        r"(?m)^\s*\)\s*(?:ON\b|;|$)",
        remaining
    )

    if end is None:
        raise ValueError(f"Schema end not found: {table}")

    block = remaining[:end.start()]

    fields = re.findall(
        r"(?m)^[ \t]*\[([^\]\r\n]+)\][ \t]+([^\r\n]+)",
        block
    )

    all_columns = [name for name, _ in fields]

    writable_columns = [
        name for name, definition in fields
        if not re.match(
            r"AS\b", definition.strip(), re.IGNORECASE
        )
    ]

    if not all_columns:
        raise ValueError(f"No schema columns: {table}")

    return all_columns, writable_columns

def clean_value(value):
    value = value.strip()

    if value.lower() in ("null", r"\n", ""):
        return ""

    return value

def load_source(table):
    content = read_source(RAW / f"{table}.csv")

    if "+|" in content[:1000]:
        raw_rows = [
            row.strip("\r\n").split("+|")
            for row in content.split("&|")
            if row.strip()
        ]
    else:
        raw_rows = []

        for line in content.splitlines():
            if not line.strip():
                continue

            if line.endswith("&|"):
                line = line[:-2]

            raw_rows.append(line.split("\t"))

    if not raw_rows:
        raise ValueError(f"Empty table: {table}")

    widths = {len(row) for row in raw_rows}

    if len(widths) != 1:
        raise ValueError(
            f"Inconsistent source row widths: "
            f"{table}: {sorted(widths)}"
        )

    width = widths.pop()

    all_columns, writable_columns = get_columns(table)

    if width == len(all_columns):
        columns = all_columns
    elif width == len(writable_columns):
        columns = writable_columns
    else:
        raise ValueError(
            f"Schema width mismatch: {table}; "
            f"data={width}, "
            f"schema={len(all_columns)}, "
            f"writable={len(writable_columns)}"
        )

    return columns, raw_rows

# STEP 4 - STANDARDIZE BUSINESS TABLES

prepared = {}

for source_table, (target_table, mapping) in TABLES.items():
    columns, raw_rows = load_source(source_table)

    positions = {
        name.lower(): index
        for index, name in enumerate(columns)
    }

    missing = [
        name for name in mapping.values()
        if name.lower() not in positions
    ]

    if missing:
        raise ValueError(
            f"Missing mapped columns: "
            f"{source_table}: {missing}"
        )

    processed_rows = []

    for raw_row in raw_rows:
        row = {
            destination: clean_value(
                raw_row[positions[source.lower()]]
            )
            for destination, source in mapping.items()
        }

        if "online_order_flag" in row:
            flag = row["online_order_flag"].lower()

            if flag in ("1", "true"):
                row["online_order_flag"] = "1"
            elif flag in ("0", "false"):
                row["online_order_flag"] = "0"
            else:
                raise ValueError("Invalid online order flag.")

        processed_rows.append(row)

    prepared[target_table] = processed_rows

    print(
        f"PASS | Prepared {target_table}: "
        f"{len(processed_rows):,} rows"
    )

# STEP 5 - PRIMARY KEY VALIDATION

PRIMARY_KEYS = {
    "categories": ("category_id",),
    "subcategories": ("subcategory_id",),
    "products": ("product_id",),
    "sales_territories": ("territory_id",),
    "customers": ("customer_id",),
    "sales_orders": ("order_id",),
    "order_details": ("order_id", "order_detail_id"),
    "product_cost_history": ("product_id", "start_date")
}

for table, keys in PRIMARY_KEYS.items():
    seen = set()

    for row in prepared[table]:
        key = tuple(row[column] for column in keys)

        if any(value == "" for value in key):
            raise ValueError(f"Null primary key: {table}")

        if key in seen:
            raise ValueError(f"Duplicate primary key: {table}")

        seen.add(key)

    print(f"PASS | Primary key: {table}")

# STEP 6 - FOREIGN KEY VALIDATION

RELATIONSHIPS = [
    ("subcategories", "category_id",
     "categories", "category_id"),

    ("products", "subcategory_id",
     "subcategories", "subcategory_id"),

    ("customers", "territory_id",
     "sales_territories", "territory_id"),

    ("sales_orders", "customer_id",
     "customers", "customer_id"),

    ("sales_orders", "territory_id",
     "sales_territories", "territory_id"),

    ("order_details", "order_id",
     "sales_orders", "order_id"),

    ("order_details", "product_id",
     "products", "product_id"),

    ("product_cost_history", "product_id",
     "products", "product_id")
]

for child, fk, parent, pk in RELATIONSHIPS:
    parent_values = {
        row[pk] for row in prepared[parent]
    }

    missing_keys = {
        row[fk]
        for row in prepared[child]
        if row[fk] and row[fk] not in parent_values
    }

    if missing_keys:
        raise ValueError(
            f"Foreign key failure: {child}.{fk}; "
            f"unmatched keys={len(missing_keys)}"
        )

    print(f"PASS | Relationship: {child} -> {parent}")

# STEP 7 - DATA VALUE VALIDATION

for table, rows in prepared.items():
    for row in rows:
        for field, value in row.items():
            if not value:
                continue

            if field.endswith("_id"):
                if int(value) <= 0:
                    raise ValueError(
                        f"Invalid identifier: {table}.{field}"
                    )

            if field.endswith("_date"):
                datetime.fromisoformat(value)

            if field in (
                "standard_cost", "list_price",
                "unit_price", "unit_price_discount",
                "subtotal", "tax_amount", "freight"
            ):
                number = Decimal(value)

                if not number.is_finite() or number < 0:
                    raise ValueError(
                        f"Invalid amount: {table}.{field}"
                    )

            if field == "quantity" and int(value) <= 0:
                raise ValueError("Invalid order quantity.")

            if field == "unit_price_discount":
                if not Decimal("0") <= Decimal(value) <= Decimal("1"):
                    raise ValueError("Invalid discount rate.")

print("PASS | Numeric, identifier and date validation")

# STEP 8 - SAVE VERIFIED CSV FILES

manifest = {
    "source_url": URL,
    "archive_sha256": hashlib.sha256(
        ARCHIVE.read_bytes()
    ).hexdigest(),
    "tables": {}
}

for table, rows in prepared.items():
    destination = PROCESSED / f"{table}.csv"

    with destination.open(
        "w", newline="", encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys())
        )

        writer.writeheader()
        writer.writerows(rows)

    with destination.open(
        newline="", encoding="utf-8"
    ) as file:
        saved_count = sum(
            1 for _ in csv.DictReader(file)
        )

    if saved_count != len(rows):
        raise ValueError(f"Saved row mismatch: {table}")

    manifest["tables"][table] = {
        "row_count": saved_count,
        "sha256": hashlib.sha256(
            destination.read_bytes()
        ).hexdigest(),
        "columns": list(rows[0])
    }

    print(f"PASS | Saved {destination.name}")

order_dates = [
    datetime.fromisoformat(row["order_date"])
    for row in prepared["sales_orders"]
]

manifest["order_date_range"] = {
    "start": min(order_dates).isoformat(),
    "end": max(order_dates).isoformat()
}

manifest["total_rows"] = sum(
    len(rows) for rows in prepared.values()
)

report = REPORTS / "dataset_manifest.json"

report.write_text(
    json.dumps(manifest, indent=2),
    encoding="utf-8"
)

# FINAL VERIFICATION

print("\n" + "=" * 60)
print("PHASE 03 - FINAL VERIFICATION")
print("=" * 60)

for table, rows in prepared.items():
    print(f"PASS | {table:<24} {len(rows):>10,}")

print("-" * 60)
print(f"TOTAL TABLES: {len(prepared)}/8")
print(f"TOTAL ROWS: {manifest['total_rows']:,}")
print(f"ORDER START: {min(order_dates).date()}")
print(f"ORDER END:   {max(order_dates).date()}")
print("PASS | Primary keys")
print("PASS | Foreign key relationships")
print("PASS | Data value validation")
print("PASS | Processed CSV row counts")
print("PASS | SHA256 dataset manifest")
print("\nPHASE 03 SUCCESSFULLY COMPLETED")
