# Security & Hardening Controls Reference

This document summarizes the defense-in-depth controls protecting `seifbassem.com` and its AI Assistant so the full posture can be audited or rebuilt cleanly from scratch.

> **Public-repo hygiene:** No secret values, project IDs, internal service URLs, or account identifiers are stored here. All sensitive values live only in Cloudflare, Google Cloud Run environment configuration, or GitHub Actions Secrets.

---

## 1. Edge Layer (Cloudflare)

| Control | Configuration | Purpose |
|---------|---------------|---------|
| **SSL/TLS Mode** | `Full (strict)` | End-to-end encrypted HTTPS between visitors, Cloudflare, and Google Cloud Run managed certificates |
| **WWW Redirect** | Built-in *Redirect from WWW to Root* (301) + proxied `CNAME www -> seifbassem.com` | Consolidates traffic on apex domain without extra Cloud Run domain mappings |
| **Bot Fight Mode** | Enabled (**Security -> Bots**) | Drops automated scanners and bot traffic at the edge |
| **HTML Edge Caching** | Cache Rule for requests where URI Path does **not** start with `/api/` (Edge TTL: 1h) | Serves crawlers and repeat visitors from edge without waking Cloud Run |
| **Origin Secret Header** | Request Header Transform Rule setting static `X-Origin-Secret` | Prevents direct `*.run.app` bypass and `CF-Connecting-IP` spoofing |
| **Edge Rate Limiting** *(Optional)* | Rate Limiting Rule on `URI Path equals /api/ask` | Stops burst floods before they reach Cloud Run |

### Rebuilding the Origin Secret Control
1. Generate a 256-bit secret locally:
   ```bash
   openssl rand -hex 32
   ```
2. In **Cloudflare -> Rules -> Request Header Transform Rules**, set static header `X-Origin-Secret` to that value for all incoming requests.
3. Pass the same value to `portfolio-web` on Cloud Run:
   ```bash
   gcloud run services update portfolio-web \
     --region <REGION> \
     --update-env-vars ORIGIN_SECRET=<GENERATED_SECRET>
   ```
   *(Enforcement in Astro activates automatically once `ORIGIN_SECRET` is set; leaving it unset disables the check for local development.)*

---

## 2. Frontend Proxy Layer (`portfolio-web` / Astro SSR)

Implemented in `astro/src/utils/requestSecurity.ts`, `astro/src/pages/api/ask.ts`, `astro/src/pages/api/warmup.ts`, and `astro/src/components/CallToAction.astro`:

- **Constant-Time Origin Secret Verification:** Uses `crypto.timingSafeEqual` to validate `X-Origin-Secret` on `/api/ask` and `/api/warmup` whenever `ORIGIN_SECRET` is configured.
- **Strict `Origin` Enforcement:** On Cloud Run (`K_SERVICE` present), `POST /api/ask` rejects requests whose `Origin` header is missing or not in `ALLOWED_ORIGINS` (defaults to `https://seifbassem.com` and `https://www.seifbassem.com`).
- **Real Client IP Forwarding:** Forwards `CF-Connecting-IP` (and `X-Forwarded-For`) to `portfolio-api` for per-IP rate limiting.
- **Lazy Backend Warmup:** `/api/warmup` triggers once only when a visitor hovers or focuses the AI textarea (`pointerenter` / `focus`), keeping `portfolio-api` scaled to zero for passive visits and crawlers.
- **Client-Side XSS Defense:** Streamed Markdown responses are sanitized with `DOMPurify` before rendering into the DOM.

---

## 3. Service-to-Service & IAM Layer (Google Cloud)

Managed in `infra/terraform/main.tf` and `astro/src/utils/cloudRunAuth.ts`:

- **Private IAM-Only Backend:** `portfolio-api` is deployed with `--no-allow-unauthenticated` (no `allUsers` invoker). Direct unauthenticated requests return `403 Forbidden`.
- **OIDC Service-to-Service Auth:** `portfolio-web` fetches and caches (50-minute TTL) short-lived Google OIDC ID tokens from the Cloud Run metadata server, attaching `Authorization: Bearer <token>` on every backend call.
- **Least-Privilege Service Accounts:**
  - `portfolio-web-sa`: Granted `roles/run.invoker` **only** on `portfolio-api`.
  - `portfolio-api-sa`: Granted `roles/aiplatform.user` and `roles/datastore.user` only (Application Default Credentials, zero static JSON keys).
- **Request-Based Scale-to-Zero:** Both Cloud Run services run with `min_instance_count = 0`, `cpu_idle = true`, and low `max_instance_count` caps (`2` for API, `3` for Web).

---

## 4. AI & Abuse Controls (`portfolio-api` / FastAPI + Firestore)

Implemented in `app/main.py`, `app/prompts.yaml`, `app/services/sanitization.py`, and `app/storage/firestore_storage.py`:

- **Two-Stage AI Pipeline:** Stage 1 (`gemini-3.5-flash-lite`) classifies whether a question is relevant to Seif's career before running Firestore Vector Search or Stage 2 (`gemini-3.8-flash`). Off-topic prompts are deflected cheaply.
- **Per-IP Persistent Rate Limiting:** SlowAPI backed by Cloud Firestore (`ratelimits` collection) enforces `RATE_LIMIT` (default `3/day` per IP), reading `CF-Connecting-IP` first.
- **Global Daily Circuit-Breaker:** A global Firestore counter (`__global_daily__`, 24-hour window) enforces `GLOBAL_DAILY_LIMIT` (default `100/day`, configurable via Terraform `global_daily_limit`) across all IPs to cap total spend against distributed abuse.
- **Prompt Injection Defense-in-Depth:**
  - Server-side input length cap (`4000` chars) and control-character stripping.
  - Pattern-based injection detection (`services/sanitization.py`) deflecting suspicious inputs before invoking LLMs.
  - Untrusted user input wrapped in `<user_question>...</user_question>` XML delimiters in both Stage 1 and Stage 2 prompts with explicit untrusted-data system instructions.
- **Error Sanitization:** Raw SDK/runtime exceptions are logged server-side only; clients receive a generic error message.
- **Billing Guardrail (GCP Console):** Configure a GCP Billing Budget Alert (e.g. $5 / $10 / $20 monthly thresholds) and conservative Gemini Platform per-minute quotas.

---

## 5. Supply Chain, Containers & CI/CD

Managed in `app/Dockerfile`, `astro/Dockerfile`, `infra/terraform/bootstrap-github.sh`, `.github/dependabot.yml`, and `.github/workflows/`:

- **Hardened Multi-Stage Containers:** Non-root runtime users (`appuser`, `nodejs`), minimal slim/Alpine base images, no build tools in runtime stages, and `.pth` file stripping in Python builder stage.
- **Strict Dependency Pinning:** CI blocks any unpinned (`>=`, `<=`, `~=`) entries in `app/requirements.txt`.
- **Dependabot with Cooldown & Grouping:** `.github/dependabot.yml` enforces a **5-day cooldown** on `npm`, `pip`, and `github-actions` updates, groups minor/patch bumps per ecosystem, ignores major Docker runtime jumps, and auto-merges only patch/minor PRs after all CI tests pass (`dependabot-auto-merge.yml`).
- **Keyless CI/CD & Isolated Bootstrap:** Workload Identity Federation (WIF), `github-deployer-sa`, and the private GCS Terraform state bucket (`--uniform-bucket-level-access`, `--public-access-prevention`, `--versioning`) are bootstrapped once via `infra/terraform/bootstrap-github.sh` outside of app Terraform state.
- **Pre-Merge & Post-Deploy Verification:** `deploy.yml` runs `pytest` (`app/tests/test_api.py`), Astro SSR smoke tests, and Docker validation on PRs, followed by direct authenticated Cloud Run post-deploy smoke tests after release.
