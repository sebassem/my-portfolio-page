# Copilot Instructions

Follow all architecture, security, style, and verification guidelines in [AGENTS.md](../AGENTS.md) as the single source of truth for this repository.

## Quick Reminders
- Stack: Astro 5 SSR (`astro/`), FastAPI + `google-genai` + Firestore Vector Search (`app/main.py`), Terraform (`infra/terraform/`), Google Cloud Run (`europe-west1`).
- Use strict `==` pinning in `app/requirements.txt`, `thinking_level` (no `temperature`/`top_p`/`top_k`) for Gemini 3.8/4, and "Gemini Platform" (not "Vertex AI") in public copy.
- Avoid em-dashes in user-facing prose, never commit secrets or project IDs, and always run `PYTHONPATH=app pytest -v app/tests/` and `cd astro && npm run build` before opening a PR.
