import pandas as pd
import streamlit as st

from frontend.dashboard_helpers import (
    APIError,
    health_api,
    query_api,
    reset_api,
    make_chart,
)


st.set_page_config(
    page_title="AI Business Intelligence",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


defaults = {
    "messages": [],
    "session_id": None,
    "backend_health": None,
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


def refresh_health():

    try:
        response = health_api()

        st.session_state.backend_health = (
            response.get("status") == "ok"
        )

    except APIError:
        st.session_state.backend_health = False


if st.session_state.backend_health is None:
    refresh_health()


with st.sidebar:

    st.title("BI Agent")

    st.caption(
        "AdventureWorks business analytics"
    )

    st.divider()

    st.subheader("System status")

    if st.session_state.backend_health:
        st.success("Backend and database connected")
    else:
        st.error("Backend unavailable")

    if st.button(
        "Refresh connection",
        width="stretch",
    ):
        refresh_health()
        st.rerun()

    st.divider()

    st.subheader("Conversation")

    if st.button(
        "New conversation",
        width="stretch",
        type="primary",
    ):

        try:

            if st.session_state.session_id:
                reset_api(
                    st.session_state.session_id
                )

            st.session_state.messages = []
            st.session_state.session_id = None
            st.rerun()

        except APIError as exc:

            if exc.status_code == 404:
                st.session_state.messages = []
                st.session_state.session_id = None
                st.rerun()

            else:
                st.error(str(exc))

    st.caption(
        "The agent remembers up to four "
        "successful conversation turns."
    )

    st.divider()

    st.subheader("Example questions")

    examples = [
        "How many shipped sales orders are there?",
        "Show monthly net revenue trends.",
        "Which five products sold the most units?",
        "Compare shipped orders by sales territory.",
        "How many orders were recorded in 2024?",
    ]

    for example in examples:
        st.markdown(f"- {example}")

    st.divider()

    st.subheader("Dataset")

    st.caption("Microsoft AdventureWorks")
    st.caption("Period: May 2022 - June 2025")
    st.caption("Database access: Read only")

    st.caption(
        "Monetary results exclude orders "
        "with an FX reference when required."
    )

    st.link_button(
        "API documentation",
        "http://127.0.0.1:8000/docs",
        width="stretch",
    )


st.title("AI-Powered Business Intelligence")

st.caption(
    "Explore sales, products, customers and territories "
    "using natural language."
)


col1, col2, col3 = st.columns(3)

col1.metric("Database tables", "8")
col2.metric("Database records", "173,552")
col3.metric("Shipped orders", "31,465")

st.caption(
    "Dataset baselines verified during database preparation."
)

st.divider()


def render_response(response, index):

    status = response.get("status", "unknown")

    if response.get("answer_verified"):
        st.success("Verified database answer")

    elif status == "rejected":
        st.warning("Request rejected by safety controls")

    elif status == "scope_unverified":
        st.warning("Business metric scope could not be verified")

    elif status == "failed":
        st.warning("The agent could not complete the query")

    if response.get("answer"):
        st.write(response["answer"])

    resolved = response.get("resolved_question")
    original = response.get("question")

    if resolved and original and resolved != original:

        with st.expander("Resolved follow-up question"):
            st.write(resolved)

    result = response.get("result")

    if isinstance(result, dict) and status == "success":

        rows = result.get("rows") or []

        if rows:

            try:
                figure, count = make_chart(rows)

                if figure is not None:

                    st.plotly_chart(
                        figure,
                        width="stretch",
                        key=f"chart_{index}",
                    )

                    if count < len(rows):
                        st.caption(
                            f"Chart shows {count} of "
                            f"{len(rows)} returned rows."
                        )

            except Exception:
                st.caption(
                    "Chart unavailable. "
                    "The result table remains available."
                )

            with st.expander(
                f"Query results ({len(rows)} rows)",
                expanded=len(rows) > 1,
            ):
                st.dataframe(
                    pd.DataFrame(rows),
                    width="stretch",
                    hide_index=True,
                )

        else:
            st.info("No matching rows were returned.")

        if result.get("truncated"):
            st.warning(
                "Result limited to the first 200 rows."
            )

        if result.get("sql"):

            with st.expander("Generated SQL"):
                st.code(
                    result["sql"],
                    language="sql",
                )

    insights = response.get("insights") or []

    if insights:

        with st.expander("Business insights"):

            for insight in insights:
                st.write(f"- {insight}")

    recommendations = (
        response.get("recommendations") or []
    )

    if recommendations:

        with st.expander("Recommendations"):

            for recommendation in recommendations:
                st.write(f"- {recommendation}")

    evidence = response.get("evidence") or []

    if evidence:

        with st.expander("Numeric verification evidence"):

            st.dataframe(
                pd.DataFrame(evidence),
                width="stretch",
                hide_index=True,
            )

    trace = response.get("trace") or []

    if trace:

        with st.expander("Agent execution trace"):

            st.write(
                "SQL generation attempts:",
                response.get("attempts", 0),
            )

            st.write(
                "Metadata tool:",
                response.get("metadata_tool")
                or "Not used",
            )

            st.code(
                "\n".join(map(str, trace)),
                language="text",
            )


if not st.session_state.messages:

    st.info(
        "Ask a question about orders, revenue, "
        "products, customers or sales performance."
    )


for index, message in enumerate(
    st.session_state.messages
):

    with st.chat_message(message["role"]):

        if message["role"] == "user":
            st.write(message["content"])

        else:
            render_response(
                message["response"],
                index,
            )


question = st.chat_input(
    "Ask a business question...",
    max_chars=1000,
    disabled=not st.session_state.backend_health,
)


if question:

    st.session_state.messages.append({
        "role": "user",
        "content": question,
    })

    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):

        try:

            with st.spinner(
                "Analyzing question and querying database..."
            ):

                response = query_api(
                    question,
                    st.session_state.session_id,
                )

            if response.get("session_id"):

                st.session_state.session_id = (
                    response["session_id"]
                )

            st.session_state.messages.append({
                "role": "assistant",
                "response": response,
            })

            render_response(
                response,
                len(st.session_state.messages) - 1,
            )

        except APIError as exc:

            st.error(str(exc))
