"""Verify the key works. Checks balance (free), then one tiny model call (fraction of a cent)."""
from llm import balance, chat

info = balance()
print(f"Spent: ${info.get('usage')}  Remaining: ${info.get('limit_remaining')}")

resp = chat([{"role": "user", "content": "Reply with just: OK"}], max_tokens=10)
print("Model reply:", resp.choices[0].message.content)
