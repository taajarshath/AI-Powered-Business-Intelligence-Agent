# System Architecture

1. Streamlit receives the user's business question.
2. FastAPI validates the input request.
3. Conversation service resolves follow-up context.
4. LangGraph routes the business request.
5. Native LLM tools discover business metadata.
6. Groq generates SQL using the semantic layer.
7. SQLGlot validates the query.
8. Approved SQL executes using read-only MySQL access.
9. Repairable errors permit bounded self-correction.
10. The insights service validates numeric evidence.
11. Streamlit displays answers, result tables and charts.

Unsafe SQL is rejected without database execution.

Conversation memory is isolated between sessions and
retains up to four successful turns.

Revenue calculations exclude tax and freight and use
the defined no-FX-reference monetary scope.
