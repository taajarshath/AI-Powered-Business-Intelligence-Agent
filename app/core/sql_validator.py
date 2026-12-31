import sqlglot

from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope

from app.tools.metadata_tools import load_semantics

MAX_ROWS = 200
MAX_SQL_LENGTH = 12000

class SQLValidationError(ValueError):
    pass

ALLOWED_FUNCTIONS = {
    "COUNT", "SUM", "AVG", "MIN", "MAX",
    "ROUND", "ABS", "CEIL", "FLOOR",
    "COALESCE", "NULLIF", "IF", "CASE",
    "LOWER", "UPPER", "TRIM",
    "CONCAT", "SUBSTRING", "LENGTH",
    "CHAR_LENGTH", "CAST",
    "YEAR", "MONTH", "DAY",
    "DATE", "DATE_FORMAT", "TIME_TO_STR",
    "TS_OR_DS_TO_DATE", "TS_OR_DS_TO_TIMESTAMP",
    "DATE_ADD", "DATE_SUB", "DATE_DIFF",
    "DATEDIFF", "TIMESTAMP_DIFF",
    "EXTRACT", "ROW_NUMBER", "RANK",
    "DENSE_RANK", "LAG", "LEAD",
    "GREATEST", "LEAST", "MOD"
}

BLOCKED_NODES = {
    "insert", "update", "delete", "drop",
    "create", "alter", "truncate", "merge",
    "command", "copy", "into", "lock",
    "grant", "revoke", "transaction",
    "commit", "rollback", "set",
    "parameter", "sessionparameter",
    "hint", "execute", "use"
}

def validate_sql(sql: str) -> str:

    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("Empty SQL.")

    sql = sql.strip()

    if len(sql) > MAX_SQL_LENGTH:
        raise SQLValidationError("SQL length limit exceeded.")

    if any(token in sql for token in (
        "/*", "*/", "--", "#", "@", "\\", "\x00"
    )):
        raise SQLValidationError(
            "Comments, variables or escape syntax not allowed."
        )

    if ";" in sql.rstrip(";"):
        raise SQLValidationError(
            "Multiple statements are not allowed."
        )

    try:
        statements = [
            statement
            for statement in sqlglot.parse(sql, read="mysql")
            if statement is not None
        ]
    except Exception as error:
        raise SQLValidationError(
            "SQL parsing failed."
        ) from error

    if len(statements) != 1:
        raise SQLValidationError(
            "Exactly one statement is required."
        )

    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union)):
        raise SQLValidationError(
            "Only SELECT queries are permitted."
        )

    semantics = load_semantics()
    allowed_tables = semantics["tables"]

    nodes = list(tree.walk())

    if len(nodes) > 1500:
        raise SQLValidationError(
            "Query complexity limit exceeded."
        )

    for node in nodes:

        if node.key.lower() in BLOCKED_NODES:
            raise SQLValidationError(
                f"Forbidden SQL operation: {node.key}"
            )

        if isinstance(node, exp.With):
            if node.args.get("recursive"):
                raise SQLValidationError(
                    "Recursive CTEs are not allowed."
                )

        if isinstance(node, exp.Table):

            if node.db or node.catalog:
                raise SQLValidationError(
                    "Qualified external schemas are forbidden."
                )

            if not isinstance(node.this, exp.Identifier):
                raise SQLValidationError(
                    "Table functions are not allowed."
                )

        if isinstance(node, exp.Func):

            name = (
                node.name.upper()
                if isinstance(node, exp.Anonymous)
                else node.sql_name().upper()
            )

            if (name not in ALLOWED_FUNCTIONS) and not isinstance(node, (exp.And, exp.Or)):
                raise SQLValidationError(
                    f"Non-approved SQL function: {name}"
                )

        if isinstance(node, exp.Star):
            if not isinstance(node.parent, exp.Count):
                raise SQLValidationError(
                    "Wildcard SELECT is not permitted."
                )

        if isinstance(node, exp.Join):

            kind = str(
                node.args.get("kind") or ""
            ).upper()

            method = str(
                node.args.get("method") or ""
            ).upper()

            if (
                kind == "CROSS"
                or method == "NATURAL"
                or not (
                    node.args.get("on")
                    or node.args.get("using")
                )
            ):
                raise SQLValidationError(
                    "Unrestricted joins are not allowed."
                )

    # Scope-aware physical table validation

    physical_tables = set()

    try:
        for scope in traverse_scope(tree):

            for _, source in scope.selected_sources.values():

                if isinstance(source, exp.Table):

                    table_name = source.name.lower()

                    if table_name not in allowed_tables:
                        raise SQLValidationError(
                            f"Unauthorized table: {table_name}"
                        )

                    physical_tables.add(table_name)

    except SQLValidationError:
        raise

    except Exception as error:
        raise SQLValidationError(
            "SQL scope validation failed."
        ) from error

    if not physical_tables:
        raise SQLValidationError(
            "Query must use an approved business table."
        )

    # Column and alias validation

    schema = {
        table: {
            column: "VARCHAR"
            for column in columns
        }
        for table, columns in allowed_tables.items()
    }

    try:
        qualify(
            tree.copy(),
            dialect="mysql",
            schema=schema,
            expand_stars=False,
            validate_qualify_columns=True,
            quote_identifiers=False,
            identify=False
        )

    except Exception as error:
        raise SQLValidationError(
            "Invalid or ambiguous column reference."
        ) from error

    # Enforce output row boundary

    limit = tree.args.get("limit")

    row_limit = MAX_ROWS + 1

    if limit is not None:

        value = limit.args.get("expression")

        if not isinstance(value, exp.Literal):
            raise SQLValidationError(
                "LIMIT must be an integer."
            )

        if not value.is_int:
            raise SQLValidationError(
                "LIMIT must be an integer."
            )

        requested = int(value.this)

        if requested < 0:
            raise SQLValidationError(
                "Invalid LIMIT."
            )

        row_limit = min(requested, MAX_ROWS + 1)

    offset = tree.args.get("offset")

    if offset is not None:

        value = offset.args.get("expression")

        if (
            not isinstance(value, exp.Literal)
            or not value.is_int
            or not 0 <= int(value.this) <= 10000
        ):
            raise SQLValidationError(
                "Invalid or excessive OFFSET."
            )

    tree = tree.limit(row_limit)

    return tree.sql(dialect="mysql")


# PHASE09_LOGICAL_OPERATOR_COMPATIBILITY
