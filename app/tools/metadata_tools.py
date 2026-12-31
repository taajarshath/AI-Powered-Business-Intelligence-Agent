from pathlib import Path
import json

from langchain_core.tools import tool

ROOT = Path(__file__).resolve().parents[2]

def load_semantics():
    path = ROOT / "app" / "core" / "business_semantics.json"

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )

@tool
def list_business_tables() -> str:
    """List approved business database tables."""

    semantics = load_semantics()

    return json.dumps({
        "tables": list(semantics["tables"])
    })

@tool
def get_table_schema(table_name: str) -> str:
    """Return approved columns for a named business table."""

    semantics = load_semantics()

    table = table_name.strip().lower()

    columns = semantics["tables"].get(table)

    if columns is None:
        return json.dumps({
            "error": "Unknown or non-approved table"
        })

    return json.dumps({
        "table": table,
        "columns": columns
    })

@tool
def get_metric_definition(metric_name: str) -> str:
    """Return an approved business KPI reference query and rules."""

    semantics = load_semantics()

    name = metric_name.strip().lower()

    query = semantics["reference_queries"].get(name)

    if query is None:
        return json.dumps({
            "error": "Unknown business metric",
            "available_metrics": list(
                semantics["reference_queries"]
            )
        })

    return json.dumps({
        "metric": name,
        "reference_query": query,
        "business_rules": semantics["business_rules"]
    })

METADATA_TOOLS = [
    list_business_tables,
    get_table_schema,
    get_metric_definition
]
