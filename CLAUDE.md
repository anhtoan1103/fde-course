# Project rules

## Secrets
- Never read, print, or edit `.env` or any file holding keys/tokens. Access is also blocked in `.claude/settings.json`.
- Code must get the key from the environment variable, never a literal:
  - Python: `os.environ["OPENROUTER_API_KEY"]` (`llm.py` loads `.env` via `python-dotenv`).
  - Shell: `$OPENROUTER_API_KEY` / PowerShell `$env:OPENROUTER_API_KEY` — pass it to commands, never echo it.
- Variables defined in `.env`: `OPENROUTER_API_KEY`. (`.env.example` is also blocked by the `.env.*` rule; update this list when adding variables.)
- Never put keys in frontend code, notes, commits, or command output. The `.githooks/pre-push` hook blocks pushes that contain secrets.

## LLM calls
- Go through `llm.py` (`chat()`), which applies the budget-safe defaults: pinned model `deepseek/deepseek-v4.1-flash-1017`, reasoning off, `max_tokens` cap, `require_parameters`. Agent loops stop at `MAX_AGENT_STEPS`.
- The OpenRouter key is for the app only; never configure it in coding assistants.
