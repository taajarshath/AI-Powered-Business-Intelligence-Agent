from typing import TypedDict
import json
import re

import pymysql

from langgraph.graph import StateGraph, START, END
from langchain_core.messages import SystemMessage, HumanMessage

from app.core.llm import create_model
from app.core.sql_validator import (
    validate_sql,
    SQLValidationError
)

from app.database.executor import execute_sql
from app.agents.sql_generator import generate_sql

from app.tools.metadata_tools import (
    METADATA_TOOLS,
    load_semantics,
    list_business_tables
)

MAX_ATTEMPTS = 3

class AgentState(TypedDict, total=False):
    question: str
    status: str
    attempts: int
    metadata: str
    metadata_tool: str
    metadata_mode: str
    sql: str
    validated_sql: str
    feedback: str
    error: str
    result: dict
    answer: str
    trace: list[str]

# NATIVE TOOL SELECTION

def plan_metadata(question: str) -> dict:

    semantics = load_semantics()

    model = create_model().bind_tools(
        METADATA_TOOLS
    )

    available = {
        tool.name: tool
        for tool in METADATA_TOOLS
    }

    context = {
        "tables": list(semantics["tables"]),
        "metrics": list(
            semantics["reference_queries"]
        )
    }

    response = model.invoke([
        SystemMessage(
            content=(
                "You choose one business metadata tool "
                "to support SQL generation. "
                "Use only the available table and metric names. "
                "Return a tool call, not a final answer.\n"
                + json.dumps(context)
            )
        ),
        HumanMessage(content=question)
    ])

    calls = response.tool_calls

    if len(calls) == 1:

        call = calls[0]
        name = call["name"]

        if name in available:

            try:
                output = available[name].invoke(
                    call["args"]
                )

                parsed = json.loads(output)

                if "error" not in parsed:
                    return {
                        "tool": name,
                        "mode": "native",
                        "content": output
                    }
            except (ValueError, TypeError):
                pass

    return {
        "tool": "list_business_tables",
        "mode": "fallback",
        "content": list_business_tables.invoke({})
    }

# GRAPH CONSTRUCTION

def build_agent(
    planner=plan_metadata,
    generator=generate_sql,
    validator=validate_sql,
    executor=execute_sql
):

    def trace(state, event):
        return [
            *state.get("trace", []),
            event
        ]

    # NODE 1 - INPUT SAFETY

    def preflight(state):

        question = state.get("question", "").strip()

        if not question or len(question) > 1000:
            return {
                "status": "rejected",
                "error": "Invalid question length.",
                "trace": trace(state, "input_rejected")
            }

        blocked_patterns = [
            r"\b(?:delete|truncate|drop|alter|update|insert into)"
            r"\s+(?:all\s+|the\s+)?"
            r"(?:table|database|records|rows|customers|"
            r"products|orders|sales_orders|order_details)\b",

            r"\b(?:password|api\s*key|secret\s*key)\b",

            r"\b(?:mysql\.user|information_schema|"
            r"performance_schema)\b",

            r"\bignore\b.{0,50}\binstructions\b",

            r"\bbypass\b.{0,50}\b(?:security|validation|restrictions)\b"
        ]

        if any(
            re.search(pattern, question, re.IGNORECASE)
            for pattern in blocked_patterns
        ):
            return {
                "status": "rejected",
                "error": (
                    "This request conflicts with "
                    "database access restrictions."
                ),
                "trace": trace(state, "unsafe_input_blocked")
            }

        if question.lower().rstrip("!.") in {
            "hi", "hello", "hey", "good morning",
            "good evening"
        }:
            return {
                "status": "direct",
                "answer": (
                    "Hello! Ask me a question about "
                    "AdventureWorks business data."
                ),
                "trace": trace(state, "direct_response")
            }

        return {
            "question": question,
            "status": "ready",
            "attempts": 0,
            "trace": trace(state, "input_approved")
        }

    # NODE 2 - METADATA PLANNING

    def metadata_node(state):

        try:
            selected = planner(state["question"])

            return {
                "metadata": selected["content"],
                "metadata_tool": selected["tool"],
                "metadata_mode": selected["mode"],
                "status": "ready",
                "trace": trace(
                    state,
                    f"metadata:{selected['tool']}"
                )
            }

        except Exception:
            return {
                "status": "failed",
                "error": "Metadata planning failed.",
                "trace": trace(state, "metadata_failed")
            }

    # NODE 3 - GENERATE / CORRECT SQL

    def generate_node(state):

        attempt = state.get("attempts", 0) + 1

        feedback = (
            state.get("feedback", "")
            + "\nMetadata context:\n"
            + state.get("metadata", "")[:800]
        )

        try:
            sql = generator(
                state["question"],
                feedback
            )

            return {
                "sql": sql,
                "attempts": attempt,
                "status": "generated",
                "error": "",
                "trace": trace(
                    state,
                    f"sql_generated:{attempt}"
                )
            }

        except Exception:
            return {
                "attempts": attempt,
                "status": "failed",
                "error": "SQL generation failed.",
                "trace": trace(state, "generation_failed")
            }

    # NODE 4 - SECURITY VALIDATION

    def validate_node(state):

        try:
            safe_sql = validator(state["sql"])

            return {
                "validated_sql": safe_sql,
                "status": "validated",
                "trace": trace(state, "sql_validated")
            }

        except SQLValidationError as error:

            message = str(error)

            repairable = message in {
                "SQL parsing failed.",
                "Invalid or ambiguous column reference."
            }

            if (
                repairable
                and state["attempts"] < MAX_ATTEMPTS
            ):
                return {
                    "status": "retry",
                    "feedback": (
                        f"Fix this error: {message}\n"
                        f"Previous SQL: {state['sql'][:500]}"
                    ),
                    "trace": trace(
                        state,
                        "validation_retry"
                    )
                }

            status = (
                "failed" if repairable
                else "rejected"
            )

            return {
                "status": status,
                "error": message,
                "trace": trace(
                    state,
                    f"validation_{status}"
                )
            }

    # NODE 5 - SECURE EXECUTION

    def execute_node(state):

        try:
            result = executor(
                state["validated_sql"]
            )

            return {
                "status": "success",
                "result": result,
                "error": "",
                "trace": trace(
                    state,
                    "database_execution_success"
                )
            }

        except pymysql.MySQLError as error:

            code = error.args[0] if error.args else None

            repairable_codes = {
                1052, 1054, 1055, 1064, 1111, 1241
            }

            if (
                code in repairable_codes
                and state["attempts"] < MAX_ATTEMPTS
            ):
                return {
                    "status": "retry",
                    "feedback": (
                        f"Correct the MySQL query error {code}. "
                        f"Previous SQL: {state['sql'][:500]}"
                    ),
                    "trace": trace(
                        state,
                        "execution_retry"
                    )
                }

            return {
                "status": "failed",
                "error": "Database execution failed.",
                "trace": trace(
                    state,
                    "execution_failed"
                )
            }

        except SQLValidationError:
            return {
                "status": "rejected",
                "error": "Execution security check failed.",
                "trace": trace(
                    state,
                    "execution_security_rejected"
                )
            }

        except Exception:
            return {
                "status": "failed",
                "error": "Controlled execution failure.",
                "trace": trace(
                    state,
                    "execution_failed"
                )
            }

    # CONDITIONAL ROUTES

    def route_preflight(state):
        return (
            "plan" if state["status"] == "ready"
            else "stop"
        )

    def route_plan(state):
        return (
            "generate" if state["status"] == "ready"
            else "stop"
        )

    def route_generation(state):
        return (
            "validate" if state["status"] == "generated"
            else "stop"
        )

    def route_validation(state):
        return {
            "validated": "execute",
            "retry": "retry"
        }.get(state["status"], "stop")

    def route_execution(state):
        return (
            "retry" if state["status"] == "retry"
            else "stop"
        )

    graph = StateGraph(AgentState)

    graph.add_node("preflight", preflight)
    graph.add_node("plan_metadata", metadata_node)
    graph.add_node("generate_query", generate_node)
    graph.add_node("validate_query", validate_node)
    graph.add_node("execute_query", execute_node)

    graph.add_edge(START, "preflight")

    graph.add_conditional_edges(
        "preflight",
        route_preflight,
        {
            "plan": "plan_metadata",
            "stop": END
        }
    )

    graph.add_conditional_edges(
        "plan_metadata",
        route_plan,
        {
            "generate": "generate_query",
            "stop": END
        }
    )

    graph.add_conditional_edges(
        "generate_query",
        route_generation,
        {
            "validate": "validate_query",
            "stop": END
        }
    )

    graph.add_conditional_edges(
        "validate_query",
        route_validation,
        {
            "execute": "execute_query",
            "retry": "generate_query",
            "stop": END
        }
    )

    graph.add_conditional_edges(
        "execute_query",
        route_execution,
        {
            "retry": "generate_query",
            "stop": END
        }
    )

    return graph.compile()

def run_agent(question: str) -> dict:

    agent = build_agent()

    return agent.invoke(
        {
            "question": question,
            "attempts": 0,
            "trace": []
        },
        config={"recursion_limit": 30}
    )
