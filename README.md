# AI-Powered Business Intelligence Agent

An agentic AI application that converts natural language business questions into validated SQL queries and database-backed business insights.

## Business Problem

Business users often depend on data analysts to retrieve information from relational databases. This project enables conversational access to business data without requiring users to write SQL manually.

## Key Features

- Natural language to SQL generation
- Native LLM tool calling
- Business semantic layer
- LangGraph agent orchestration
- Controlled SQL self-correction
- SQLGlot query validation
- Read-only MySQL database execution
- Grounded numeric answers
- Business insights and recommendations
- Conversation memory
- FastAPI backend
- Streamlit dashboard
- Plotly interactive charts
- Automated AI evaluation

<!-- DASHBOARD_DEMO_START -->
## Dashboard Demonstration

The following dashboard-only screenshots were cropped from the live local dashboard verification captures. They demonstrate database-backed answers, conversational context and interactive charts.

### 1. Conversational Business Intelligence

Verified shipped order results: **31,465** total, **14,244** in 2024 and **3,830** in the 2023 follow-up. Each response includes access to result data, generated SQL and execution evidence.

![Live dashboard showing verified answers and follow-up context](docs/screenshots/conversation_demo.webp)

### 2. Monthly Net Revenue Trend

The query returned **38 monthly records** and generated an interactive Plotly line chart. Monetary results are restricted to orders without a currency-rate reference; no exchange-rate conversion is applied.

![Live monthly net revenue line chart and result table](docs/screenshots/monthly_revenue_demo.webp)

### 3. Top Five Products by Units Sold

The live product comparison returned five products, led by AWC Logo Cap (8,311 units). The screenshot records the original ID-labelled chart; the later tested chart logic prefers readable product names when available.

![Live top five products bar chart and product result table](docs/screenshots/top_products_demo.webp)

<!-- DASHBOARD_DEMO_END -->

## Architecture

Business User -> Streamlit -> FastAPI -> Conversation Service -> LangGraph Agent -> Groq LLM -> SQL Validation -> MySQL -> Verified Results

## Technology Stack

| Component | Technology |
|---|---|
| Programming | Python 3.11 |
| LLM Provider | Groq |
| LLM Model | openai/gpt-oss-120b |
| Agent Framework | LangGraph |
| LLM Integration | LangChain |
| Database | MySQL 8 |
| SQL Validation | SQLGlot |
| Database Access | SQLAlchemy and PyMySQL |
| Backend | FastAPI |
| Frontend | Streamlit |
| Visualization | Plotly |
| Data Processing | Pandas |
| HTTP Client | HTTPX |
| Testing | Python automated verification |
| Version Control | Git |

## Dataset

Microsoft AdventureWorks sample business dataset.

| Table | Records |
|---|---:|
| Categories | 4 |
| Subcategories | 37 |
| Products | 504 |
| Sales Territories | 10 |
| Customers | 19,820 |
| Sales Orders | 31,465 |
| Order Details | 121,317 |
| Product Cost History | 395 |
| Total | 173,552 |

Processed data period: May 30, 2022 to June 29, 2025.

## Verified Business KPIs

| Metric | Value |
|---|---:|
| Shipped Orders | 31,465 |
| Distinct Purchasing Customers | 19,119 |
| Units Sold | 274,914 |
| No-FX-Reference Orders | 17,489 |
| Scoped Net Revenue | 72,418,506.32 |
| Scoped Average Order Value | 4,140.80 |

Monetary metrics exclude orders with a currency-rate reference. No currency conversion is applied.

## Evaluation Results

| Category | Result |
|---|---:|
| SQL Result Accuracy | 30/30 |
| SQL Security | 25/25 |
| Numeric Evidence | 10/10 |
| Monetary Scope | 10/10 |
| FastAPI Regression | 10/10 |
| Chart Generation | 10/10 |
| Live LLM Accuracy | 5/5 |
| Overall | 100/100 |

The recorded evaluation achieved a 100% pass rate across 95 controlled regression cases and five live LLM questions.

These results represent the tested scenarios, not universal AI accuracy.

## SQL Security

- Read-only database account
- Approved table and column validation
- Unsafe SQL rejection
- Restricted SQL functions
- Maximum 200 returned rows
- Database execution timeout
- Bounded SQL correction attempts
- Protected credential configuration

## Example Questions

- How many shipped sales orders are there?
- Show monthly net revenue trends.
- Which five products sold the most units?
- Compare orders across sales territories.
- How many shipped orders were recorded in 2024?
- What about 2023?

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health | Database health |
| POST | /query | Business question |
| POST | /session/reset | Conversation reset |
| GET | /docs | Swagger documentation |
| GET | /openapi.json | API specification |

## Installation and Startup

See [Setup Guide](docs/setup.md) for complete installation instructions.

After environment and database setup, start FastAPI:

    .\.venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000

Start Streamlit in a separate terminal:

    .\.venv\Scripts\python.exe -m streamlit run frontend/dashboard.py --server.address 127.0.0.1 --server.port 8501

Dashboard: http://127.0.0.1:8501

API documentation: http://127.0.0.1:8000/docs

## Project Structure

    app/
        agents/
        api/
        core/
        database/
        services/
        tools/
    frontend/
    evaluation/
    scripts/
    sql/
    docs/
    reports/
    requirements.txt
    requirements-lock.txt
    README.md

## Documentation

- [System Architecture](docs/architecture.md)
- [Setup Guide](docs/setup.md)
- [Evaluation Report](docs/evaluation.md)
- [System Limitations](docs/limitations.md)

## Data Source and Reference

Microsoft AdventureWorks:
https://github.com/microsoft/sql-server-samples

Design reference studied:
https://github.com/IshaanLabs/langgraph-text-to-sql-agent

The project was implemented independently using the reference for design research.

## Author

Taaj Arshath

Portfolio project focused on Generative AI, Agentic AI and Business Intelligence.
