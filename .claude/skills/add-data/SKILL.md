---
name: add-data
description: Save a link or a piece of useful information into docs/notes.md. Use when the user runs /add-data or asks to save/remember a link, fact, or note for the course.
argument-hint: <url or text> [optional description]
---

# add-data

Save the following into `docs/notes.md`:

$ARGUMENTS

## How to file it

1. Read `docs/notes.md` first.
2. Pick the section:
   - **URL** → add a row to the `## Links` table: `| <short label> | <url> |`.
     - Label: use the user's description if given; otherwise derive a short one from the URL (e.g. `github.com/owner/repo` → `owner/repo (GitHub)`). Do not fetch the page unless the user asks.
     - Replace the empty `|  |  |` placeholder row if present, otherwise append after the last row. Keep one empty placeholder row out — don't add new blank rows.
   - **Short fact** (one line: a number, a rule, a setting) → add a bullet under `## Useful info`. Fill the empty `- ` bullet if present.
   - **Longer text** → add under `## Notes` as a `### <short title> (YYYY-MM-DD)` subsection using today's date. Fill the empty `### ` heading if present.
3. If the item is already in the file (same URL or same fact), don't duplicate it — tell the user it's already there.
4. Never save API keys, tokens, passwords, or anything that looks like a secret (e.g. `sk-...`). Refuse and explain briefly.
5. Use Edit, not a full rewrite. Reply with one line saying what was added and to which section.
