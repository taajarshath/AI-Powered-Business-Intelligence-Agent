# Installation Guide

Requirements: Python 3.11, MySQL 8, Git, Groq API key.

Run these commands from the project root on a fresh checkout.

## 1. Python Environment

    py -3.11 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
    .\.venv\Scripts\python.exe -m pip check

## 2. Dataset Preparation

    .\.venv\Scripts\python.exe -m scripts.prepare_dataset

## 3. MySQL Initialization

    .\.venv\Scripts\python.exe -m scripts.import_mysql

Provide local administrator credentials when requested.
The script initializes the database and restricted agent account.

Inspect the import script before rerunning it on an existing database.

## 4. Semantic Layer

    .\.venv\Scripts\python.exe -m scripts.build_semantic_layer

## 5. Groq Configuration

    .\.venv\Scripts\python.exe -m scripts.verify_llm

Provide a valid Groq API key when requested.

Local configuration is stored in .env.
Never commit or share this file.

## 6. Backend

    .\.venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000

## 7. Frontend

In a separate terminal:

    .\.venv\Scripts\python.exe -m streamlit run frontend/dashboard.py --server.address 127.0.0.1 --server.port 8501

## 8. Evaluation

    .\.venv\Scripts\python.exe -m evaluation.run_evaluation

Evaluation requires the prepared CSV files, MySQL and Groq access.
