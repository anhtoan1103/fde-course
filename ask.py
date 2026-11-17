"""Terminal command for the model.

  ask "your question"        one-shot answer
  ask                        interactive chat (type 'exit' to quit)
  ask --balance              show remaining credit (free)
"""
import sys

from llm import balance, chat

MAX_TURNS = 20  # chat history is resent each turn, so cap it to protect the budget


def one_shot(question):
    resp = chat([{"role": "user", "content": question}])
    print(resp.choices[0].message.content)


def interactive():
    messages = [{"role": "system", "content": "You are a helpful assistant. Be concise."}]
    print("Chat mode. Type 'exit' to quit.")
    while True:
        try:
            user = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if user.lower() in {"exit", "quit"}:
            break
        if not user:
            continue
        messages.append({"role": "user", "content": user})
        reply = chat(messages).choices[0].message.content
        print(f"\nai> {reply}")
        messages.append({"role": "assistant", "content": reply})
        if len(messages) > MAX_TURNS * 2:
            messages = messages[:1] + messages[-MAX_TURNS * 2:]


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--balance"]:
        info = balance()
        print(f"Spent: ${info.get('usage')}  Remaining: ${info.get('limit_remaining')}")
    elif args:
        one_shot(" ".join(args))
    else:
        interactive()
