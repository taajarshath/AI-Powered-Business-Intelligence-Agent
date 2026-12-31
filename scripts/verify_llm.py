from pathlib import Path
from getpass import getpass
import json

from dotenv import dotenv_values, set_key
from groq import Groq

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    ToolMessage
)

from app.core.llm import create_model

from app.tools.metadata_tools import (
    METADATA_TOOLS,
    list_business_tables,
    get_table_schema,
    get_metric_definition
)

ROOT = Path.cwd()
ENV = ROOT / ".env"
config = dotenv_values(ENV)

model_id = config.get(
    "LLM_MODEL",
    "openai/gpt-oss-120b"
)

print("=" * 60)
print("PHASE 06 - LLM AND NATIVE TOOL CALLING")
print("=" * 60)

# STEP 1 - API KEY

key = config.get("GROQ_API_KEY")

if not key:
    key = getpass(
        "Enter Groq API key: "
    ).strip()

if not key:
    raise ValueError("API key cannot be empty.")

# STEP 2 - MODEL ACCESS

try:
    client = Groq(
        api_key=key,
        timeout=60,
        max_retries=2
    )

    available_models = {
        model.id
        for model in client.models.list().data
    }

    if model_id not in available_models:
        raise RuntimeError(
            f"Configured model not available: {model_id}"
        )

    print("PASS | Groq API authentication")
    print(f"PASS | Model available: {model_id}")

    # STEP 3 - LOCAL TOOL VERIFICATION

    tables = json.loads(
        list_business_tables.invoke({})
    )

    assert len(tables["tables"]) == 8

    print("PASS | Table discovery tool")

    schema = json.loads(
        get_table_schema.invoke({
            "table_name": "order_details"
        })
    )

    assert "quantity" in schema["columns"]
    assert "unit_price_discount" in schema["columns"]

    print("PASS | Schema discovery tool")

    metric = json.loads(
        get_metric_definition.invoke({
            "metric_name": "monetary_kpis"
        })
    )

    assert "reference_query" in metric
    assert "business_rules" in metric

    print("PASS | Business metric tool")

    invalid = json.loads(
        get_table_schema.invoke({
            "table_name": "mysql.user"
        })
    )

    assert "error" in invalid

    print("PASS | Unauthorized table request blocked")

    # STEP 4 - NATIVE LLM TOOL CALLING

    model = create_model(key)

    bound_model = model.bind_tools(
        METADATA_TOOLS
    )

    messages = [
        SystemMessage(
            content=(
                "You are a business intelligence assistant. "
                "Use the appropriate tool to retrieve requested "
                "metadata. Never invent schema information. "
                "After receiving the tool result, answer using "
                "its exact column names without calling another tool."
            )
        ),
        HumanMessage(
            content=(
                "What columns are available in the "
                "order_details table? List all column names."
            )
        )
    ]

    response = bound_model.invoke(messages)

    calls = response.tool_calls

    if not calls:
        raise RuntimeError(
            "LLM did not perform native tool calling."
        )

    if len(calls) != 1:
        raise RuntimeError(
            "Expected one metadata tool call."
        )

    call = calls[0]

    if call["name"] != "get_table_schema":
        raise RuntimeError(
            f"Unexpected tool selected: {call['name']}"
        )

    if call["args"].get("table_name") != "order_details":
        raise RuntimeError(
            "Incorrect table selected."
        )

    print("PASS | Native LLM tool call received")
    print(f"Selected tool: {call['name']}")
    print(f"Arguments: {call['args']}")

    tool_result = get_table_schema.invoke(call["args"])

    messages.append(response)

    messages.append(
        ToolMessage(
            content=tool_result,
            tool_call_id=call["id"],
            name=call["name"]
        )
    )

    final = bound_model.invoke(messages)

    if final.tool_calls:
        raise RuntimeError(
            "Unexpected additional tool call."
        )

    answer = final.content

    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("No text answer received.")

    if not all(
        column.lower() in answer.lower()
        for column in schema["columns"]
    ):
        raise RuntimeError(
            "Final answer omitted required schema columns."
        )

    print("PASS | Tool result returned to LLM")
    print("PASS | Final answer contains verified schema")

    # STEP 5 - SAVE VERIFIED LOCAL CONFIGURATION

    set_key(
        str(ENV),
        "GROQ_API_KEY",
        key,
        quote_mode="always"
    )

    if dotenv_values(ENV).get("GROQ_API_KEY") != key:
        raise RuntimeError(
            "API configuration verification failed."
        )

    report = {
        "provider": "Groq",
        "model": model_id,
        "authentication": "PASS",
        "local_tools": 3,
        "native_tool_calling": "PASS",
        "selected_tool": call["name"],
        "tool_arguments": call["args"],
        "unauthorized_table_blocked": True,
        "answer": answer
    }

    (ROOT / "reports" / "llm_verification.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    print("\nVERIFIED LLM RESPONSE")
    print(answer)

    print("\n" + "=" * 60)
    print("PHASE 06 - FINAL VERIFICATION")
    print("=" * 60)

    print("PASS | Groq authentication")
    print("PASS | LLM model availability")
    print("PASS | Three business metadata tools")
    print("PASS | Unauthorized table protection")
    print("PASS | Native LLM tool selection")
    print("PASS | Tool execution and response")
    print("PASS | Verified final answer")
    print("PASS | Local API configuration saved")
    print("PASS | Verification report saved")

    print("\nPHASE 06 SUCCESSFULLY COMPLETED")

except Exception as error:
    safe_message = str(error).replace(
        key, "[REDACTED]"
    )

    print(f"\nFAIL | {type(error).__name__}")
    print(safe_message)

    raise SystemExit(1) from None
