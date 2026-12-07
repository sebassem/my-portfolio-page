# AGENTS.md — `sebassem/my-portfolio-page` (`seifbassem.com`)

Guidance for AI coding agents working on Seif Bassem's portfolio website and AI assistant.

## Architecture & Tech Stack
- **Frontend (`astro/`):** Astro 5 SSR (`@astrojs/node`), Tailwind CSS v4 (Neo-brutalist theme), `Google Sans Flex` + `Google Sans Code`, deployed on **Google Cloud Run (`portfolio-web`, `europe-west1`)** behind Cloudflare.
- **Backend (`app/`):** FastAPI (Python 3.12) deployed on **Google Cloud Run (`portfolio-api`, private IAM-only)**.
  - **AI (Gemini Platform via `google-genai`):** Stage 1 classifier (`gemini-3.5-flash-lite`), Stage 2 RAG SSE streaming (`gemini-3.8-flash`, parameterized via `GEMINI_MODEL`), embeddings (`text-embedding-005`, 768-dim).
  - **Data (Cloud Firestore Native):** `portfolio_chunks` (768-dim `COSINE` vector search via `find_nearest()`) + `ratelimits` (SlowAPI per-IP `3/day` + global daily circuit-breaker `100/day`).
- **Infrastructure (`infra/terraform/`):** Terraform with GCS remote state. Long-lived GitHub WIF OIDC + GCS state bucket are bootstrapped once outside Terraform state via `infra/terraform/bootstrap-github.sh`.
- **CI/CD (`.github/workflows/`):** `deploy.yml` (path-filtered pre-merge tests, Cloud Run deploy, Firestore RAG sync, direct Cloud Run post-deploy smoke test), `terraform.yml` (manual plan/apply/destroy), `dependabot-auto-merge.yml` (patch/minor auto-merge with 5-day cooldown).

## Non-Negotiable Rules
1. **Strict Dependency Pinning:** Every package in `app/requirements.in` and `app/requirements.txt` MUST use `==` pinning (never `>=`, `<=`, or `~=`). CI enforces this.
2. **Gemini 3.8 / 4 API Rules:** Always control reasoning with `thinking_level` (`LOW`, `MEDIUM`, `HIGH`). Never pass deprecated/unsupported sampling parameters (`temperature`, `top_p`, `top_k`, `frequency_penalty`, `presence_penalty`, `candidate_count`) to `GenerateContentConfig`.
3. **Zero-Trust Security Invariants:**
   - Keep `portfolio-api` private (`--no-allow-unauthenticated`). Only `portfolio-web-sa` holds `roles/run.invoker`, authenticating via short-lived OIDC ID tokens (`astro/src/utils/cloudRunAuth.ts`).
   - Preserve `X-Origin-Secret` (`timingSafeEqual`) and `ALLOWED_ORIGINS` checks in `astro/src/utils/requestSecurity.ts`.
   - Keep `<user_question>...</user_question>` XML delimiters in `app/prompts.yaml`, input sanitization in `app/services/sanitization.py`, `DOMPurify` on the client, and generic sanitized SSE error messages.
   - Never commit secrets, project IDs, internal `*.run.app` URLs, or static JSON keys.
   - Never move WIF or `github-deployer-sa` back into app Terraform state (prevents GCP's 30-day WIF soft-delete trap on `terraform destroy`).
4. **Portfolio Content & RAG Sync:**
   - Valid `category` enum values in `astro/src/content.config.ts`: `['AI', 'Architecture', 'Community', 'Public speaking']` (never `Contributions`).
   - Any file added or updated under `astro/src/content/portfolio/**` (Markdown or PDF) is automatically chunked and synced to Firestore Vector Search on push to `main`.
5. **Writing & Branding Style:**
   - Use **Gemini Platform** (not "Vertex AI") in public-facing copy and docs.
   - Avoid em-dashes (`—`) in user-facing copy and documentation; use colons, commas, parentheses, or hyphens instead.
   - Keep `CallToAction.astro` warmup lazy (triggered on `focus`/`pointerenter`, never unconditionally on page load).

## Verification Commands
Run these before opening a PR:
- **Backend tests:** `PYTHONPATH=app pytest -v app/tests/`
- **RAG ingestion dry-run:** `python app/scripts/ingest_portfolio.py --dry-run`
- **Pinning check:** `! grep -E '^[a-zA-Z].*>=|^[a-zA-Z].*<=|^[a-zA-Z].*~=' app/requirements.txt`
- **Frontend build:** `cd astro && npm run build`

## Git & PR Workflow
- `main` is protected and requires PR reviews. Always create a feature branch, open a PR, and never force-push or bypass branch protection.
- See `docs/security-hardening.md` for full hardening controls and `infra/terraform/README.md` for deployment steps.
