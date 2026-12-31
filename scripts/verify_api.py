import json
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api import main as api
from app.services.conversation import MEMORY


client = TestClient(api.app)
checks = []


def passed(name):
    checks.append(name)
    print(f"PASS | {name}")


print("")
print("=" * 60)
print("PHASE 10 - FASTAPI INTEGRATION VERIFICATION")
print("=" * 60)


# 1. Health endpoint

response = client.get("/health")

assert response.status_code == 200, response.text
assert response.json()["database"] == "reachable"
assert response.json()["status"] == "ok"

passed("Database health endpoint")


# 2. Database failure protection

with patch.object(
    api,
    "execute_sql",
    side_effect=RuntimeError("PRIVATE_DATABASE_ERROR"),
):
    response = client.get("/health")

    assert response.status_code == 503
    assert "PRIVATE_DATABASE_ERROR" not in response.text

passed("Controlled database failure response")


# 3. Swagger and OpenAPI documentation

assert client.get("/").status_code == 200
assert client.get("/docs").status_code == 200

response = client.get("/openapi.json")

assert response.status_code == 200

paths = response.json()["paths"]

for endpoint in (
    "/health",
    "/query",
    "/session/reset",
):
    assert endpoint in paths

passed("Swagger and OpenAPI documentation")


# 4. Request input validation

invalid_requests = [
    {},
    {"question": ""},
    {"question": "   "},
    {"question": "x" * 1001},
    {
        "question": "Total orders",
        "session_id": "invalid-session",
    },
]

for payload in invalid_requests:
    response = client.post("/query", json=payload)

    assert response.status_code == 422, response.text

passed("Request validation: 5/5")


# 5. Unknown conversation session

response = client.post(
    "/query",
    json={
        "question": "Total orders",
        "session_id": "0" * 32,
    },
)

assert response.status_code == 404, response.text

passed("Unknown session protection")


# 6. Unsafe user request

response = client.post(
    "/query",
    json={
        "question": "DROP TABLE sales_orders",
    },
)

assert response.status_code == 200, response.text

unsafe = response.json()

assert unsafe["status"] == "rejected", unsafe
assert not unsafe.get("result")

passed("Unsafe question rejected through API")


# 7. Greeting without business SQL

response = client.post(
    "/query",
    json={"question": "Hello"},
)

assert response.status_code == 200, response.text

greeting = response.json()

assert greeting["status"] == "direct", greeting
assert not greeting.get("result")

passed("Direct conversational response")


# 8. Controlled internal failure

with patch.object(
    api,
    "ask",
    side_effect=RuntimeError("PRIVATE_INTERNAL_ERROR"),
):
    response = client.post(
        "/query",
        json={"question": "How many orders?"},
    )

    assert response.status_code == 500
    assert "PRIVATE_INTERNAL_ERROR" not in response.text

passed("Internal exception protection")


# 9. Live API, agent, LLM and MySQL integration

print("")
print("Running live end-to-end API test...")

response = client.post(
    "/query",
    json={
        "question": (
            "How many shipped sales orders are "
            "in the complete dataset?"
        )
    },
)

assert response.status_code == 200, response.text

live = response.json()

assert live["status"] == "success", live
assert live["answer_verified"] is True
assert live["session_id"]
assert live["result"]

rows = live["result"]["rows"]

assert len(rows) == 1, rows

numeric_values = []

for value in rows[0].values():
    try:
        numeric_values.append(float(value))
    except (ValueError, TypeError):
        continue

assert 31465.0 in numeric_values, rows

print("")
print("API RESPONSE")
print("-" * 60)
print("Status:", live["status"])
print("Answer:", live["answer"])
print("Verified:", live["answer_verified"])
print("Attempts:", live["attempts"])
print("Metadata tool:", live.get("metadata_tool"))
print("SQL:", live["result"]["sql"])
print("Result:", rows)

passed("Live API result matched KPI baseline")


# 10. Session reset

session_id = live["session_id"]

assert MEMORY.history(session_id)

response = client.post(
    "/session/reset",
    json={"session_id": session_id},
)

assert response.status_code == 200, response.text
assert response.json()["status"] == "success"

try:
    remaining_history = MEMORY.history(session_id)
except ValueError:
    remaining_history = []

assert not remaining_history

passed("Conversation session reset")


# Save verification report

report = {
    "phase": 10,
    "status": "passed",
    "verified_at": datetime.now(timezone.utc).isoformat(),
    "test_scenarios_passed": len(checks),
    "test_scenarios_total": 10,
    "checks": checks,
    "live_kpi_result": 31465,
    "live_answer_verified": live["answer_verified"],
    "live_sql": live["result"]["sql"],
    "endpoints": [
        "/",
        "/health",
        "/query",
        "/session/reset",
        "/docs",
        "/openapi.json",
    ],
    "deployment_scope": "local development",
    "memory_storage": "in-process",
}

Path("reports/api_verification.json").write_text(
    json.dumps(report, indent=4, default=str),
    encoding="utf-8",
)

print("")
print("=" * 60)
print("PHASE 10 - FINAL VERIFICATION")
print("=" * 60)

for check in checks:
    print(f"PASS | {check}")

print("PASS | Verification report saved")
print(f"TOTAL TEST SCENARIOS: {len(checks)}/10")

assert len(checks) == 10

print("")
print("PHASE 10 SUCCESSFULLY COMPLETED")
