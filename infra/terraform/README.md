# Google Cloud Run Infrastructure (Terraform)

This directory provisions a parallel Google Cloud Run deployment for `seifbassem.com` in `europe-west1`, allowing full end-to-end testing on `*.run.app` before cutting over DNS from Azure.

## Architecture

- **Cloud Run (`portfolio-web`)**: Public Astro 5 SSR frontend (`min_instance_count = 0`, `512Mi`, `1 vCPU`).
- **Cloud Run (`portfolio-api`)**: Private IAM-only FastAPI AI assistant (`--no-allow-unauthenticated`). Only `portfolio-web-sa` holds `roles/run.invoker`.
- **Vertex AI (`google-genai`)**:
  - Stage 2 RAG streaming: `gemini-3.8-flash` (default, `thinking_level = LOW`; swappable to `gemini-4-hydrogen` via `gemini_model` variable or Cloud Run env var `GEMINI_MODEL`).
  - Stage 1 classifier: `gemini-3.5-flash-lite` (`GEMINI_CLASSIFIER_MODEL`).
  - Embeddings: `text-embedding-005` (768 dimensions).
- **Cloud Firestore (Native mode)**:
  - `portfolio_chunks` collection with a 768-dim flat vector index (`COSINE` distance).
  - `ratelimits` collection for persistent per-IP SlowAPI rate limiting.
- **Artifact Registry (`portfolio`)**: Private Docker repository in `europe-west1` with a cleanup policy keeping the 5 newest image versions (stays within the 0.5 GB free tier).
- **Workload Identity Federation (WIF)**: Keyless GitHub Actions OIDC authentication restricted to `sebassem/my-portfolio-page`.

## Parallel Deployment Steps

1. **Provision GCP infrastructure:**
   ```bash
   cd infra/terraform
   cp terraform.tfvars.example terraform.tfvars
   # Edit terraform.tfvars and set project_id
   terraform init
   terraform apply
   ```
   *(If your project already has a `(default)` Firestore database, import it first: `terraform import google_firestore_database.default "projects/<PROJECT_ID>/databases/(default)"`.)*

2. **Configure GitHub Repository Secrets & Variables:**
   Copy the Terraform outputs into **Settings -> Secrets and variables -> Actions**:
   - **Repository Variables**:
     - `GCP_PROJECT_ID` = `<your-gcp-project-id>`
     - `GCP_REGION` = `europe-west1`
   - **Repository Secrets**:
     - `GCP_WORKLOAD_IDENTITY_PROVIDER` = output `workload_identity_provider`
     - `GCP_SERVICE_ACCOUNT` = output `github_deployer_service_account`

3. **Run the initial parallel deployments (GitHub Actions -> `workflow_dispatch`):**
   - Run **GCP - Ingest Portfolio Content to Firestore Vector Search** (`gcp-ingest-portfolio.yml`) to embed all 26 portfolio files (Markdown + `SeifBassem.pdf`) into Firestore.
   - Run **GCP - Build and Deploy API (Cloud Run)** (`gcp-build-api.yml`).
   - Run **GCP - Build and Deploy Astro Web (Cloud Run)** (`gcp-build-astro.yml`).

4. **Test on the Cloud Run URL:**
   - Open the `portfolio_web_url` output from Terraform.
   - Verify homepage, portfolio items, dynamic blog posts, AI assistant streaming (on-topic + off-topic + rate limit after 3 questions).
   - Verify direct unauthenticated `curl` to `portfolio_api_url` returns `403 Forbidden`.

5. **Switch Models Anytime (Zero Code Changes):**
   To test `gemini-4-hydrogen` instead of `gemini-3.8-flash`:
   ```bash
   gcloud run services update portfolio-api \
     --region europe-west1 \
     --update-env-vars GEMINI_MODEL=gemini-4-hydrogen
   ```

6. **Cutover & Azure Cleanup (when ready):**
   - Map `seifbassem.com` in Cloud Run domain mappings (or Cloudflare Worker/CNAME) and update Cloudflare DNS.
   - Monitor for 48 hours, then remove the Azure Resource Group and legacy Azure Bicep/workflow files in a follow-up PR.
