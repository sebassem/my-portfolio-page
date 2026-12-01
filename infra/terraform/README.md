# Google Cloud Run Infrastructure (Terraform)

This directory provisions the Google Cloud Run deployment for `seifbassem.com` in `europe-west1`.

## Two-Layer Design (Safe to Destroy & Recreate)

1. **One-Time Bootstrap (`bootstrap-github.sh`):** Creates the long-lived Workload Identity Federation (WIF) pool/provider, `github-deployer-sa`, and GCS Terraform state bucket outside of Terraform state. This guarantees `terraform destroy` never breaks GitHub Actions auth or hits GCP's 30-day WIF soft-delete window.
2. **App Terraform (`main.tf`):** Manages Cloud Run (`portfolio-web`, `portfolio-api`), Artifact Registry (`portfolio`), Firestore Native + 768-dim vector index, and least-privilege runtime service accounts (`portfolio-web-sa`, `portfolio-api-sa`), with state stored in GCS.

## Deployment Steps

### 1. Run the One-Time Bootstrap Script (Local)
```bash
chmod +x infra/terraform/bootstrap-github.sh
./infra/terraform/bootstrap-github.sh <YOUR_GCP_PROJECT_ID> europe-west1 sebassem/my-portfolio-page
```

### 2. Configure GitHub Variables & Secrets
Add the printed outputs to **Settings -> Secrets and variables -> Actions**:
- **Variables:** `GCP_PROJECT_ID`, `GCP_REGION`, `GCP_TF_STATE_BUCKET`
- **Secrets:** `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT`

### 3. Provision Infrastructure
Run **Actions -> `Terraform Infrastructure (Plan / Apply / Destroy)`** (`terraform.yml`) with `action = apply` (and optionally choose `gemini_model`, e.g. `gemini-3.8-flash` or `gemini-4-hydrogen`).

### 4. Deploy & Ingest
Pushes to `main` automatically deploy only the changed components via **`Deploy Portfolio (Cloud Run & Firestore)`** (`deploy.yml`). You can also trigger it manually via `workflow_dispatch` with checkboxes for `deploy_api`, `deploy_web`, and `ingest_portfolio`.
