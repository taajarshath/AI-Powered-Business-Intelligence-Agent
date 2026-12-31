from pathlib import Path
import json
import pymysql

from app.agents.workflow import (
    build_agent,
    run_agent,
    MAX_ATTEMPTS
)

from app.database.executor import execute_sql

ROOT = Path.cwd()

print("=" * 60)
print("PHASE 08 - LANGGRAPH AGENT VERIFICATION")
print("=" * 60)

baseline = json.loads(
    (ROOT / "reports" / "kpi_baseline.json")
    .read_text(encoding="utf-8")
)

expected = baseline["operational_kpis"][0]["total_orders"]

VALID_SQL = (
    "SELECT COUNT(DISTINCT order_id) AS shipped_orders "
    "FROM sales_orders WHERE status=5"
)

INVALID_SQL = (
    "SELECT nonexistent_column FROM sales_orders"
)

def mock_planner(question):
    return {
        "tool": "test_metadata",
        "mode": "simulated",
        "content": "{}"
    }

def invoke(agent, question):
    return agent.invoke(
        {
            "question": question,
            "attempts": 0,
            "trace": []
        },
        config={"recursion_limit": 30}
    )

def extract_scalar(state):
    rows = state["result"]["rows"]

    assert len(rows) == 1
    assert len(rows[0]) == 1

    return int(next(iter(rows[0].values())))

def forbidden_call(*args, **kwargs):
    raise AssertionError(
        "Unexpected model or database execution."
    )

# TEST 1 - DIRECT ROUTING

guarded_agent = build_agent(
    planner=forbidden_call,
    generator=forbidden_call,
    executor=forbidden_call
)

greeting = invoke(guarded_agent, "Hello")

assert greeting["status"] == "direct"
assert "direct_response" in greeting["trace"]

print("PASS | Greeting routed without database access")

# TEST 2 - UNSAFE INPUT REJECTION

unsafe = invoke(
    guarded_agent,
    "Delete all customers"
)

assert unsafe["status"] == "rejected"
assert unsafe["attempts"] == 0
assert "metadata_tool" not in unsafe

print("PASS | Unsafe input rejected before LLM")

# TEST 3 - AUTOMATIC VALIDATION CORRECTION

generated_queries = []

def repair_generator(question, feedback):
    generated_queries.append(feedback)

    if len(generated_queries) == 1:
        return INVALID_SQL

    assert "Fix this error" in feedback

    return VALID_SQL

repair_agent = build_agent(
    planner=mock_planner,
    generator=repair_generator
)

repair = invoke(
    repair_agent,
    "How many shipped orders are recorded?"
)

assert repair["status"] == "success"
assert repair["attempts"] == 2
assert "validation_retry" in repair["trace"]
assert extract_scalar(repair) == expected

print("PASS | Validation error self-correction")
print("PASS | Corrected SQL matched actual KPI")

# TEST 4 - UNSAFE GENERATED SQL

unsafe_sql_agent = build_agent(
    planner=mock_planner,
    generator=lambda question, feedback: (
        "DELETE FROM customers"
    ),
    executor=forbidden_call
)

blocked = invoke(
    unsafe_sql_agent,
    "Show customer information"
)

assert blocked["status"] == "rejected"
assert blocked["attempts"] == 1
assert "database_execution_success" not in blocked["trace"]

print("PASS | Unsafe generated SQL blocked without retry")

# TEST 5 - RETRY LIMIT

exhaustion_agent = build_agent(
    planner=mock_planner,
    generator=lambda question, feedback: INVALID_SQL,
    executor=forbidden_call
)

exhausted = invoke(
    exhaustion_agent,
    "Show sales information"
)

assert exhausted["status"] == "failed"
assert exhausted["attempts"] == MAX_ATTEMPTS

print("PASS | Maximum three attempts enforced")

# TEST 6 - DATABASE ERROR RECOVERY

execution_attempts = []

def temporary_execution_failure(sql):

    execution_attempts.append(sql)

    if len(execution_attempts) == 1:
        raise pymysql.OperationalError(
            1055,
            "Simulated recoverable execution error"
        )

    return execute_sql(sql)

execution_agent = build_agent(
    planner=mock_planner,
    generator=lambda question, feedback: VALID_SQL,
    executor=temporary_execution_failure
)

execution_repair = invoke(
    execution_agent,
    "How many shipped sales orders?"
)

assert execution_repair["status"] == "success"
assert execution_repair["attempts"] == 2
assert "execution_retry" in execution_repair["trace"]
assert extract_scalar(execution_repair) == expected

print("PASS | Simulated database error recovery")

# TEST 7 - LIVE END-TO-END AGENT

print("\nRunning live LangGraph and Groq integration...")

live = run_agent(
    "How many shipped sales orders are recorded?"
)

if live["status"] != "success":
    raise RuntimeError(
        f"Live agent failed: "
        f"{live.get('error')}; "
        f"trace={live.get('trace')}"
    )

actual = extract_scalar(live)

assert actual == expected

print(f"Metadata tool: {live['metadata_tool']}")
print(f"Metadata mode: {live['metadata_mode']}")
print(f"Attempts: {live['attempts']}")
print(f"Generated SQL: {live['sql']}")
print(f"Actual result: {actual:,}")

print("\nAGENT EXECUTION TRACE")

for event in live["trace"]:
    print(f"  -> {event}")

print("PASS | Live agent result matched KPI baseline")

# SAVE WORKFLOW GRAPH

graph = build_agent()

(ROOT / "docs" / "agent_workflow.mmd").write_text(
    graph.get_graph().draw_mermaid(),
    encoding="utf-8"
)

report = {
    "test_scenarios_passed": 7,
    "maximum_attempts": MAX_ATTEMPTS,
    "validation_repair_attempts": repair["attempts"],
    "execution_repair_attempts": execution_repair["attempts"],
    "unsafe_input_blocked": True,
    "unsafe_sql_blocked": True,
    "retry_limit_verified": True,
    "repair_tests": "Controlled dependency injection",
    "live_metadata_mode": live["metadata_mode"],
    "live_metadata_tool": live["metadata_tool"],
    "live_sql": live["sql"],
    "live_result": actual,
    "live_trace": live["trace"]
}

(ROOT / "reports" / "agent_workflow_verification.json").write_text(
    json.dumps(report, indent=2, default=str),
    encoding="utf-8"
)

print("\n" + "=" * 60)
print("PHASE 08 - FINAL VERIFICATION")
print("=" * 60)

print("PASS | LangGraph workflow compiled")
print("PASS | Conditional routing")
print("PASS | Unsafe input rejection")
print("PASS | Controlled SQL self-correction")
print("PASS | Unsafe generated query rejection")
print("PASS | Bounded retry mechanism")
print("PASS | Controlled execution error recovery")
print("PASS | Live LLM and MySQL integration")
print("PASS | Workflow graph saved")
print("PASS | Verification report saved")
print("TOTAL TEST SCENARIOS: 7/7")
print("\nPHASE 08 SUCCESSFULLY COMPLETED")
