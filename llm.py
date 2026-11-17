"""OpenRouter client preconfigured with the course's recommended, budget-safe settings."""
import json
import os
import urllib.request

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL = "deepseek/deepseek-v4.1-flash-1017"  # pinned version; avoid ~ aliases
DEFAULT_MAX_TOKENS = 1000
MAX_AGENT_STEPS = 10  # use this as the step limit in any agent loop

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)


def chat(messages, max_tokens=DEFAULT_MAX_TOKENS, reasoning="none", **kwargs):
    """Call the model with recommended defaults. Extra kwargs (tools, response_format...) pass through."""
    return client.chat.completions.create(
        model=MODEL,
        messages=messages,
        max_tokens=max_tokens,
        extra_body={
            "reasoning": {"effort": reasoning},
            "provider": {"require_parameters": True},
        },
        **kwargs,
    )


def balance():
    """Free call: returns key info incl. limit_remaining and usage (USD)."""
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
    )
    with urllib.request.urlopen(req) as r:
        return json.load(r)["data"]
