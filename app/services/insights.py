from decimal import Decimal, InvalidOperation
import re

import pandas as pd
import sqlglot

from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

def label(column):
    return column.replace("_", " ").capitalize()

def format_value(value):

    if value is None:
        return "Not available"

    if isinstance(value, bool):
        return str(value)

    if isinstance(value, int):
        return f"{value:,}"

    try:
        number = Decimal(str(value))

        if number.is_finite():
            return format(number, ",f")

    except InvalidOperation:
        pass

    return str(value)

def conjuncts(expression):

    if isinstance(expression, exp.Paren):
        yield from conjuncts(expression.this)

    elif isinstance(expression, exp.And):
        yield from conjuncts(expression.this)
        yield from conjuncts(expression.expression)

    else:
        yield expression

def verify_currency_scope(sql):

    try:
        tree = sqlglot.parse_one(
            sql, read="mysql"
        )

        found = False

        for scope in traverse_scope(tree):

            for alias, (_, source) in scope.selected_sources.items():

                if (
                    not isinstance(source, exp.Table)
                    or source.name.lower() != "sales_orders"
                ):
                    continue

                found = True

                where = scope.expression.args.get("where")

                if where is None:
                    return False

                approved = False

                for condition in conjuncts(where.this):

                    if not isinstance(condition, exp.Is):
                        continue

                    column = condition.this

                    if (
                        isinstance(column, exp.Column)
                        and column.name.lower() == "currency_rate_id"
                        and column.table.lower() in ("", alias.lower())
                        and isinstance(condition.expression, exp.Null)
                    ):
                        approved = True

                if not approved:
                    return False

        return found

    except Exception:
        return False

def verify_evidence(rows, evidence):

    if rows and not evidence:
        return False

    for item in evidence:

        index = item["row_index"]
        column = item["column"]

        if not 0 <= index < len(rows):
            return False

        if column not in rows[index]:
            return False

        if rows[index][column] != item["value"]:
            return False

    return True

def build_answer(question, result):

    rows = result["rows"]
    columns = result["columns"]

    if len(rows) != result["row_count"]:
        raise ValueError("Result row count mismatch.")

    financial = bool(re.search(
        r"\b(revenue|profit|aov|average order value|"
        r"sales amount|sales value|total sales|net sales)\b",
        question.lower()
    ))

    financial = financial or any(
        re.search(
            r"revenue|gross_profit|sales_amount|"
            r"average_order_value",
            column.lower()
        )
        for column in columns
    )

    if financial and not verify_currency_scope(result["sql"]):

        return {
            "status": "scope_unverified",
            "answer": (
                "The monetary result could not be verified "
                "against the approved currency scope. "
                "Please request revenue for orders without "
                "a currency-rate reference."
            ),
            "answer_verified": False,
            "insights": [],
            "recommendations": [],
            "evidence": []
        }

    profit_requested = bool(
        re.search(r"\bprofit\b", question, re.IGNORECASE)
    ) or any(
        "profit" in column.lower()
        for column in columns
    )

    if profit_requested:

        required = {
            "covered_lines",
            "missing_cost_lines",
            "ambiguous_cost_lines",
            "estimated_covered_gross_profit"
        }

        if (
            not required.issubset(columns)
            or "product_cost_history"
                not in result["sql"].lower()
        ):
            return {
                "status": "scope_unverified",
                "answer": (
                    "Profit cannot be presented without "
                    "verified historical-cost coverage. "
                    "Ask for estimated covered gross profit "
                    "and historical cost coverage."
                ),
                "answer_verified": False,
                "insights": [],
                "recommendations": [],
                "evidence": []
            }

    if not rows:
        return {
            "status": "success",
            "answer": "No matching records were found.",
            "answer_verified": True,
            "insights": [],
            "recommendations": [],
            "evidence": []
        }

    frame = pd.DataFrame(rows)

    evidence = []
    insights = []
    recommendations = []

    def add_evidence(index, column):

        value = rows[index][column]

        item = {
            "row_index": index,
            "column": column,
            "value": value
        }

        if item not in evidence:
            evidence.append(item)

        return f"{label(column)}: {format_value(value)}"

    # Scalar KPI or first result rows

    if len(rows) == 1:

        answer = "\n".join(
            add_evidence(0, column)
            for column in columns
            if column in rows[0]
        )

    else:

        answer = (
            f"The query returned {len(rows):,} rows."
            "\n\nFirst results:"
        )

        for index in range(min(3, len(rows))):

            fields = [
                add_evidence(index, column)
                for column in columns[:6]
                if column in rows[index]
            ]

            answer += "\n- " + " | ".join(fields)

        # Deterministic numeric insights

        for column in frame.columns:

            if not re.search(
                r"revenue|total|quantity|units|count|"
                r"profit|amount|cost|price",
                column.lower()
            ):
                continue

            if column.lower().endswith("_id"):
                continue

            numeric = []

            for index, value in enumerate(frame[column]):

                try:
                    number = Decimal(str(value))

                    if number.is_finite():
                        numeric.append((index, number))

                except InvalidOperation:
                    pass

            if len(numeric) < 2:
                continue

            maximum = max(numeric, key=lambda item: item[1])
            minimum = min(numeric, key=lambda item: item[1])

            if maximum[1] == minimum[1]:
                continue

            insights.append(
                "Highest among returned rows - "
                + add_evidence(maximum[0], column)
                + f" (row {maximum[0] + 1})"
            )

            insights.append(
                "Lowest among returned rows - "
                + add_evidence(minimum[0], column)
                + f" (row {minimum[0] + 1})"
            )

            recommendations.append(
                "Review the business factors behind "
                "the variation among these returned groups."
            )

            break

    if result.get("truncated"):
        answer += (
            "\n\nOnly the first 200 result rows are displayed. "
            "Insights refer only to those returned rows."
        )

    if financial:
        answer += (
            "\n\nMonetary scope: orders without a currency-rate "
            "reference. No exchange-rate conversion applied."
        )

    if profit_requested:
        answer += (
            "\n\nProfit is an estimate restricted to lines "
            "with a uniquely matched historical product cost. "
            "It does not represent verified total company profit."
        )

    verified = verify_evidence(rows, evidence)

    if not verified:
        raise ValueError("Answer evidence verification failed.")

    return {
        "status": "success",
        "answer": answer,
        "answer_verified": verified,
        "insights": insights,
        "recommendations": recommendations,
        "evidence": evidence
    }
