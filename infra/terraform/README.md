# Google Cloud Run Infrastructure (Terraform)

This directory provisions a parallel Google Cloud Run deployment for `seifbassem.com` in `europe-west1`, allowing full end-to-end testing on `*.run.app` before cutting over DNS from Azure.

## Two-Layer Design (Safe to Destroy & Recreate)

1. **One-Time Bootstrap (`bootstrap-github.sh`):** Creates the long-lived Workload Identity Federation (WIF) pool/provider, `github-deployer-sa`, and GCS Terraform state bucket **outside** of Terraform state. This guarantees `terraform destroy` never breaks GitHub Actions auth or hits GCP's 30-day WIF soft-delete window.
2. **App Terraform (`main.tf`):** Manages Cloud Run (`portfolio-web`, `portfolio-api`), Artifact Registry (`portfolio`), Firestore Native + 768-dim vector index, and least-privilege runtime service accounts (`portfolio-web-sa`, `portfolio-api-sa`), with state stored in GCS.

## Parallel Deployment Steps

### 1. Run the One-Time Bootstrap Script (Local)
Authenticate with `gcloud auth login` to your target GCP project/org, then run:
```bash
chmod +x infra/terraform/bootstrap-github.sh
./infra/terraform/bootstrap-github.sh <YOUR_GCP_PROJECT_ID> europe-west1 sebassem/my-portfolio-page
```
The script creates:
- GCS bucket `gs://<YOUR_GCP_PROJECT_ID>-tfstate` (uniform access + versioning enabled)
- Workload Identity Pool (`github-actions-pool`) + OIDC Provider (`github-oidc-provider`)
- Service Account `github-deployer-sa` with WIF binding and Terraform/CI/CD IAM roles

### 2. Add Printed Values to GitHub
Go to **Repository -> Settings -> Secrets and variables -> Actions**:
- **Variables:**
  - `GCP_PROJECT_ID`
  - `GCP_REGION` (`europe-west1`)
  - `GCP_TF_STATE_BUCKET` (`<YOUR_GCP_PROJECT_ID>-tfstate`)
- **Secrets:**
  - `GCP_WORKLOAD_IDENTITY_PROVIDER`
  - `GCP_SERVICE_ACCOUNT`

### 3. Deploy App Infrastructure (GitHub Actions or Local)
**Via GitHub Actions:**
Run **GCP - Terraform Infrastructure (Plan / Apply / Destroy)** (`gcp-deploy-infra.yml`) with `action = apply` (and optionally pick `gemini_model = gemini-3.8-flash` or `gemini-4-hydrogen`).

**Or locally:**
```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars and set project_id
terraform init \
  -backend-config="bucket=<YOUR_GCP_PROJECT_ID>-tfstate" \
  -backend-config="prefix=portfolio/prod"
terraform apply
```
*(If your project already has a `(default)` Firestore database, import it once: `terraform import google_firestore_database.default "projects/<PROJECT_ID>/databases/(default)"`.)*

### 4. Deploy Code & Ingest Portfolio Docs
Trigger these 3 workflows via **Actions -> Run workflow**:
1. **GCP - Ingest Portfolio Content to Firestore Vector Search** (`gcp-ingest-portfolio.yml`)
2. **GCP - Build and Deploy API (Cloud Run)** (`gcp-build-api.yml`)
3. **GCP - Build and Deploy Astro Web (Cloud Run)** (`gcp-build-astro.yml`)

### 5. Test & Cutover
- Open the `portfolio_web_url` (`*.run.app`) from Terraform outputs and test the site + AI assistant.
- Verify direct unauthenticated `curl` to `portfolio_api_url` returns `403 Forbidden`.
- Tear down cleanly anytime via `gcp-deploy-infra.yml` (`action = destroy`) without affecting GitHub Actions auth or GCS state.
- When ready for production cutover, map `seifbassem.com` in Cloud Run and update Cloudflare DNS.
