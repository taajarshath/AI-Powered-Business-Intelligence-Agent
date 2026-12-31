import logging
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.database.executor import execute_sql
from app.services.conversation import MEMORY, ask


logger = logging.getLogger(__name__)


app = FastAPI(
    title="AI-Powered Business Intelligence Agent",
    description=(
        "Conversational business intelligence using LangGraph, "
        "Groq LLM, secure Text-to-SQL and MySQL."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


QuestionText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=1000,
    ),
]

SessionID = Annotated[
    str,
    StringConstraints(
        pattern=r"^[a-f0-9]{32}$",
    ),
]


class QueryRequest(BaseModel):
    question: QuestionText
    session_id: SessionID | None = None


class QueryResponse(BaseModel):
    session_id: str | None = None
    question: str | None = None
    resolved_question: str | None = None
    status: str
    answer: str | None = None
    answer_verified: bool = False
    attempts: int = 0
    metadata_tool: str | None = None
    metadata_mode: str | None = None
    result: dict[str, Any] | None = None
    insights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[Any] = Field(default_factory=list)


class ResetRequest(BaseModel):
    session_id: SessionID


class ResetResponse(BaseModel):
    status: str
    message: str


def require_session(session_id: str) -> None:
    try:
        MEMORY.history(session_id)

    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Conversation session not found.",
        ) from None


@app.get("/")
def root():
    return {
        "service": "AI-Powered Business Intelligence Agent",
        "version": "1.0.0",
        "documentation": "/docs",
        "health": "/health",
    }


@app.get("/health")
def health():
    try:
        execute_sql(
            "SELECT order_id FROM sales_orders LIMIT 1"
        )

    except Exception as exc:
        logger.warning(
            "Database health check failed: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=503,
            detail="Database service unavailable.",
        ) from None

    return {
        "status": "ok",
        "service": "bi-agent",
        "database": "reachable",
        "llm": "not_checked",
        "version": "1.0.0",
    }


@app.post(
    "/query",
    response_model=QueryResponse,
)
def query(request: QueryRequest):

    if request.session_id:
        require_session(request.session_id)

    try:
        response = ask(
            question=request.question,
            session_id=request.session_id,
        )

        return QueryResponse.model_validate(response)

    except Exception as exc:
        logger.error(
            "Query service failure: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to process the business question.",
        ) from None


@app.post(
    "/session/reset",
    response_model=ResetResponse,
)
def reset_session(request: ResetRequest):

    require_session(request.session_id)

    try:
        MEMORY.clear(request.session_id)

    except Exception as exc:
        logger.error(
            "Session reset failure: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to reset conversation.",
        ) from None

    return {
        "status": "success",
        "message": "Conversation memory cleared.",
    }
