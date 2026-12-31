from pathlib import Path
import json

from app.services.insights import (
    build_answer,
    verify_evidence
)

from app.services.conversation import (
    ask,
    MemoryStore
)

from app.database.executor import execute_sql

ROOT = Path.cwd()

print("=" * 60)
print("PHASE 09 - INSIGHTS AND CONVERSATION VERIFICATION")
print("=" * 60)

# TEST 1 - SCALAR ANSWER GROUNDING

result = {
    "sql": (
        "SELECT COUNT(*) AS shipped_orders "
        "FROM sales_orders WHERE status=5"
    ),
    "columns": ["shipped_orders"],
    "rows": [{"shipped_orders": 31465}],
    "row_count": 1,
    "truncated": False
}

answer = build_answer(
    "How many shipped orders?",
    result
)

assert answer["answer_verified"]
assert "31,465" in answer["answer"]

print("PASS | Result-grounded scalar answer")

# TEST 2 - TAMPERED EVIDENCE

tampered = [{
    "row_index": 0,
    "column": "shipped_orders",
    "value": 99999
}]

assert not verify_evidence(
    result["rows"], tampered
)

print("PASS | Invented numeric evidence rejected")

# TEST 3 - MULTI-ROW INSIGHTS

sample = {
    "sql": (
        "SELECT product_id, quantity "
        "FROM order_details LIMIT 3"
    ),
    "columns": ["product_id", "quantity"],
    "rows": [
        {"product_id": 1, "quantity": 5},
        {"product_id": 2, "quantity": 15},
        {"product_id": 3, "quantity": 8}
    ],
    "row_count": 3,
    "truncated": False
}

insight = build_answer(
    "Show product quantities",
    sample
)

assert insight["answer_verified"]
assert len(insight["insights"]) == 2

print("PASS | Deterministic business insights")

# TEST 4 - CURRENCY SCOPE PROTECTION

unscoped = {
    "sql": (
        "SELECT SUM(subtotal) AS revenue "
        "FROM sales_orders"
    ),
    "columns": ["revenue"],
    "rows": [{"revenue": "100.00"}],
    "row_count": 1,
    "truncated": False
}

assert build_answer(
    "Total revenue", unscoped
)["status"] == "scope_unverified"

scoped = dict(unscoped)

scoped["sql"] += (
    " WHERE status=5 "
    "AND currency_rate_id IS NULL"
)

assert build_answer(
    "Total revenue", scoped
)["answer_verified"]

print("PASS | Monetary scope validation")

# TEST 5 - SESSION ISOLATION

store = MemoryStore()

first_session = store.create()
second_session = store.create()

store.remember(
    first_session,
    "How many shipped orders in 2024?"
)

assert len(store.history(first_session)) == 1
assert store.history(second_session) == []

def forbidden(*args, **kwargs):
    raise AssertionError(
        "Unexpected LLM or database call."
    )

isolated = ask(
    "What about 2023?",
    session_id=second_session,
    store=store,
    agent_runner=forbidden,
    resolver=forbidden
)

assert isolated["status"] == "clarification"

print("PASS | Independent conversation sessions")

# TEST 6 - LIVE FIRST QUESTION

def expected_orders(year):

    sql = (
        "SELECT COUNT(*) AS total_orders "
        "FROM sales_orders "
        "WHERE status=5 "
        f"AND order_date >= '{year}-01-01' "
        f"AND order_date < '{year + 1}-01-01'"
    )

    return int(
        execute_sql(sql)["rows"][0]["total_orders"]
    )

expected_2024 = expected_orders(2024)
expected_2023 = expected_orders(2023)

print("\nStarting live conversation test...")

first = ask(
    "How many shipped sales orders were recorded in 2024?"
)

if first["status"] != "success":
    raise RuntimeError(first["answer"])

actual_2024 = int(
    next(iter(first["result"]["rows"][0].values()))
)

assert first["answer_verified"]
assert actual_2024 == expected_2024

print(f"Question 1 result: {actual_2024:,}")
print("PASS | Live initial question verified")

# TEST 7 - LIVE FOLLOW-UP

second = ask(
    "What about 2023?",
    session_id=first["session_id"]
)

if second["status"] != "success":
    raise RuntimeError(second["answer"])

actual_2023 = int(
    next(iter(second["result"]["rows"][0].values()))
)

assert "2023" in second["resolved_question"]
assert second["answer_verified"]
assert actual_2023 == expected_2023

print(
    "Resolved follow-up:",
    second["resolved_question"]
)

print(f"Question 2 result: {actual_2023:,}")

print("PASS | Live conversational follow-up verified")

report = {
    "test_scenarios_passed": 7,
    "answer_method": "Deterministic evidence-based rendering",
    "currency_scope_validation": True,
    "session_isolation_test": "PASS",
    "initial_question": first["question"],
    "initial_result": actual_2024,
    "followup_question": second["question"],
    "resolved_followup": second["resolved_question"],
    "followup_result": actual_2023
}

(
    ROOT / "reports" / "conversation_verification.json"
).write_text(
    json.dumps(report, indent=2),
    encoding="utf-8"
)

print("\n" + "=" * 60)
print("PHASE 09 - FINAL VERIFICATION")
print("=" * 60)

print("PASS | Grounded answer generation")
print("PASS | Numeric evidence verification")
print("PASS | Business insights")
print("PASS | Monetary scope protection")
print("PASS | Conversation session isolation")
print("PASS | Live initial question")
print("PASS | Live follow-up question")
print("PASS | Verification report saved")
print("TOTAL TEST SCENARIOS: 7/7")
print("\nPHASE 09 SUCCESSFULLY COMPLETED")
