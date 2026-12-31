from pathlib import Path
import os

from dotenv import dotenv_values
from langchain_groq import ChatGroq

ROOT = Path(__file__).resolve().parents[2]

def create_model(api_key=None):
    config = dotenv_values(ROOT / ".env")

    key = api_key or config.get("GROQ_API_KEY")

    if not key:
        raise ValueError("Groq API key is missing.")

    os.environ["GROQ_API_KEY"] = key

    return ChatGroq(
        model=config.get(
            "LLM_MODEL",
            "openai/gpt-oss-120b"
        ),
        temperature=0,
        timeout=60,
        max_retries=2
    )
