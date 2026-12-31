import json
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

from frontend.dashboard_helpers import (
    APIError,
    make_chart,
    health_api,
    query_api,
    reset_api,
)


checks = []


def passed(name):
    checks.append(name)
    print(f"PASS | {name}")


print("")
print("=" * 60)
print("PHASE 11 - DASHBOARD VERIFICATION")
print("=" * 60)


# 1. Time-series chart

figure, count = make_chart([
    {"year": 2023, "orders": 3830},
    {"year": 2024, "orders": 14244},
])

assert figure is not None
assert figure.data[0].type == "scatter"
assert count == 2

passed("Automatic time-series chart")


# 2. Category comparison chart

figure, count = make_chart([
    {"product_name": "Product A", "units": 120},
    {"product_name": "Product B", "units": 90},
])

assert figure is not None
assert figure.data[0].type == "bar"
assert count == 2

passed("Automatic category comparison chart")


# 3. Unsupported chart handling

assert make_chart([]) == (None, 0)

assert make_chart([
    {"total_orders": 31465}
]) == (None, 0)

passed("Empty and scalar result handling")


# 4. API client integration contract

session_id = "1" * 32

sample_response = {
    "session_id": session_id,
    "question": "How many shipped orders?",
    "resolved_question": "How many shipped orders?",
    "status": "success",
    "answer": "Shipped order count: 31,465",
    "answer_verified": True,
    "attempts": 1,
    "metadata_tool": "get_metric_definition",
    "result": {
        "sql": (
            "SELECT COUNT(*) AS shipped_order_count "
            "FROM sales_orders WHERE status = 5"
        ),
        "rows": [
            {"shipped_order_count": 31465}
        ],
        "truncated": False,
    },
    "insights": [],
    "recommendations": [],
    "evidence": [],
    "trace": ["database_execution_success"],
}


def mock_handler(request):

    if request.url.path == "/health":
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "database": "reachable",
            },
        )

    if request.url.path == "/query":

        payload = json.loads(request.content)

        assert payload["question"]

        return httpx.Response(
            200,
            json=sample_response,
        )

    if request.url.path == "/session/reset":

        payload = json.loads(request.content)

        assert payload["session_id"] == session_id

        return httpx.Response(
            200,
            json={"status": "success"},
        )

    return httpx.Response(404)


transport = httpx.MockTransport(mock_handler)

assert health_api(transport)["status"] == "ok"

assert query_api(
    "How many shipped orders?",
    transport=transport,
)["answer_verified"]

assert reset_api(
    session_id,
    transport=transport,
)["status"] == "success"

passed("Frontend API request contracts")


# 5. API error handling

error_transport = httpx.MockTransport(
    lambda request: httpx.Response(503)
)

try:
    health_api(error_transport)
except APIError as exc:
    assert exc.status_code == 503
else:
    raise AssertionError("API failure was not handled.")

passed("Controlled backend error handling")


# 6 and 7. Streamlit application tests

with patch(
    "frontend.dashboard_helpers.health_api",
    return_value={"status": "ok"},
), patch(
    "frontend.dashboard_helpers.query_api",
    return_value=sample_response,
):

    app = AppTest.from_file(
        str(Path(__file__).resolve().parents[1] / "frontend" / "dashboard.py"),
        default_timeout=30,
    )

    app.run()

    assert not app.exception, app.exception
    assert len(app.chat_input) == 1

    passed("Streamlit dashboard initial rendering")

    app.chat_input[0].set_value(
        "How many shipped orders?"
    ).run()

    assert not app.exception, app.exception
    assert len(app.session_state["messages"]) == 2

    assert (
        app.session_state["session_id"]
        == session_id
    )

    passed("Dashboard chat and session integration")


report = {
    "phase": 11,
    "status": "passed",
    "verified_at": (
        datetime.now(timezone.utc).isoformat()
    ),
    "test_scenarios_passed": len(checks),
    "test_scenarios_total": 7,
    "checks": checks,
    "api_responses": "mocked",
    "frontend": "Streamlit",
    "visualization": "Plotly",
}

assert len(checks) == 7

Path(
    "reports/dashboard_verification.json"
).write_text(
    json.dumps(report, indent=4),
    encoding="utf-8",
)

print("")
print("PASS | Dashboard verification report saved")
print(f"TOTAL TEST SCENARIOS: {len(checks)}/7")
