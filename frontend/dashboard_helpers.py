from typing import Any

import httpx
import pandas as pd
import plotly.express as px


API_URL = "http://127.0.0.1:8000"


class APIError(Exception):

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def api_request(
    method,
    path,
    payload=None,
    transport=None,
):

    try:
        with httpx.Client(
            base_url=API_URL,
            timeout=httpx.Timeout(300.0, connect=5.0),
            trust_env=False,
            transport=transport,
        ) as client:

            response = client.request(
                method,
                path,
                json=payload,
            )

    except httpx.TimeoutException:
        raise APIError(
            "The request timed out. Please try again."
        ) from None

    except httpx.RequestError:
        raise APIError(
            "Cannot connect to the FastAPI backend."
        ) from None

    if response.status_code != 200:

        messages = {
            404: "Conversation expired. Start a new conversation.",
            422: "Invalid question or session.",
            500: "The agent could not process the request.",
            503: "Database service is unavailable.",
        }

        raise APIError(
            messages.get(
                response.status_code,
                "Unexpected backend response.",
            ),
            response.status_code,
        )

    try:
        data = response.json()
    except ValueError:
        raise APIError(
            "Invalid response from backend."
        ) from None

    if not isinstance(data, dict):
        raise APIError("Invalid backend response format.")

    return data


def health_api(transport=None):
    return api_request(
        "GET",
        "/health",
        transport=transport,
    )


def query_api(question, session_id=None, transport=None):

    return api_request(
        "POST",
        "/query",
        {
            "question": question,
            "session_id": session_id,
        },
        transport=transport,
    )


def reset_api(session_id, transport=None):

    return api_request(
        "POST",
        "/session/reset",
        {"session_id": session_id},
        transport=transport,
    )


def readable_name(name):
    return str(name).replace("_", " ").title()


def make_chart(rows):

    if not rows or len(rows) < 2:
        return None, 0

    frame = pd.DataFrame(rows)

    if len(frame.columns) < 2:
        return None, 0

    numeric = []

    for column in frame.columns:

        if pd.api.types.is_bool_dtype(frame[column]):
            continue

        converted = pd.to_numeric(
            frame[column],
            errors="coerce",
        )

        if (
            frame[column].notna().any()
            and converted.notna().sum()
            == frame[column].notna().sum()
        ):
            frame[column] = converted
            numeric.append(column)

    def is_dimension(column):

        name = str(column).lower()

        return (
            name.endswith("_id")
            or name in {
                "id", "year", "month",
                "quarter", "day", "period"
            }
            or "date" in name
            or "month" in name
            or "year" in name
        )

    measures = [
        column
        for column in numeric
        if not is_dimension(column)
    ]

    if not measures:
        return None, 0

    y = measures[0]

    dimensions = [
        column
        for column in frame.columns
        if column != y
        and (
            column not in numeric
            or is_dimension(column)
        )
        and frame[column].notna().all()
        and frame[column].is_unique
    ]

    if not dimensions:
        return None, 0

    # PHASE12_PREFER_READABLE_LABELS
    time_dimensions = [
        c for c in dimensions
        if any(
            token in str(c).lower()
            for token in ("date", "month", "year", "period")
        )
    ]

    named_dimensions = [
        c for c in dimensions
        if str(c).lower().endswith("_name")
        or str(c).lower() in {
            "name", "product", "category", "territory"
        }
    ]

    preferred = time_dimensions or named_dimensions or dimensions
    x = preferred[0]

    frame = frame.dropna(subset=[x, y])

    if len(frame) < 2:
        return None, 0

    x_name = str(x).lower()

    is_time = any(
        token in x_name
        for token in (
            "date", "month", "year",
            "quarter", "period",
        )
    )

    labels = {
        x: readable_name(x),
        y: readable_name(y),
    }

    if is_time:

        frame = frame.sort_values(x)

        figure = px.line(
            frame,
            x=x,
            y=y,
            markers=True,
            labels=labels,
            template="plotly_white",
        )

        figure.update_traces(
            line_color="#2563EB",
            line_width=3,
        )

    else:

        frame = frame.head(30)

        frame[x] = frame[x].astype(str)

        figure = px.bar(
            frame,
            x=x,
            y=y,
            labels=labels,
            template="plotly_white",
            color_discrete_sequence=["#2563EB"],
        )

        figure.update_xaxes(type="category")

    figure.update_layout(
        height=340,
        margin=dict(l=20, r=20, t=20, b=20),
        showlegend=False,
        hovermode="closest",
    )

    return figure, len(frame)
