from openai import OpenAI
import os

model = "google/gemini-2.5-flash"
assistant = "Gemini"

def get_client():
    """Build an OpenAI-compatible client pointed at OpenRouter."""
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.environ["OPENROUTER_API_KEY"]
    )
