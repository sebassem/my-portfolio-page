#!/usr/bin/env bash
# =============================================================================
# One-Time Bootstrap Script: GitHub Actions WIF OIDC + Terraform GCS State
# =============================================================================
# Creates the long-lived foundation resources OUTSIDE of the app Terraform state
# so you can freely `terraform destroy` and recreate the app environment without
# breaking GitHub Actions authentication or hitting GCP's 30-day WIF soft-delete.
#
# Usage:
#   ./infra/terraform/bootstrap-github.sh <GCP_PROJECT_ID> [REGION] [GITHUB_REPO]
#
# Example:
#   ./infra/terraform/bootstrap-github.sh my-portfolio-gcp europe-west1 sebassem/my-portfolio-page
# =============================================================================

set -euo pipefail

PROJECT_ID="${1:-}"
REGION="${2:-europe-west1}"
GITHUB_REPO="${3:-sebassem/my-portfolio-page}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Usage: $0 <GCP_PROJECT_ID> [REGION] [GITHUB_REPO]"
  exit 1
fi

TF_STATE_BUCKET="${TF_STATE_BUCKET:-${PROJECT_ID}-tfstate}"
POOL_ID="github-actions-pool"
PROVIDER_ID="github-oidc-provider"
SA_NAME="github-deployer-sa"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

echo "==> Configuring project: ${PROJECT_ID} (region: ${REGION}, repo: ${GITHUB_REPO})"
gcloud config set project "${PROJECT_ID}" >/dev/null

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"

echo "==> 1/5 Enabling bootstrap APIs..."
gcloud services enable \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  sts.googleapis.com \
  storage.googleapis.com \
  cloudresourcemanager.googleapis.com \
  serviceusage.googleapis.com

echo "==> 2/5 Creating GCS bucket for Terraform remote state (gs://${TF_STATE_BUCKET})..."
if ! gcloud storage buckets describe "gs://${TF_STATE_BUCKET}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${TF_STATE_BUCKET}" \
    --location="${REGION}" \
    --uniform-bucket-level-access \
    --public-access-prevention
else
  echo "    Bucket gs://${TF_STATE_BUCKET} already exists, skipping creation."
fi
gcloud storage buckets update "gs://${TF_STATE_BUCKET}" --versioning >/dev/null

echo "==> 3/5 Creating Workload Identity Pool & GitHub OIDC Provider..."
if ! gcloud iam workload-identity-pools describe "${POOL_ID}" --location="global" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create "${POOL_ID}" \
    --location="global" \
    --display-name="GitHub Actions Pool" \
    --description="OIDC identity pool for GitHub Actions deployments"
else
  echo "    Pool ${POOL_ID} already exists, skipping creation."
fi

if ! gcloud iam workload-identity-pools providers describe "${PROVIDER_ID}" \
  --location="global" \
  --workload-identity-pool="${POOL_ID}" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc "${PROVIDER_ID}" \
    --location="global" \
    --workload-identity-pool="${POOL_ID}" \
    --display-name="GitHub OIDC Provider" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository=='${GITHUB_REPO}'"
else
  echo "    Provider ${PROVIDER_ID} already exists, skipping creation."
fi

echo "==> 4/5 Creating Service Account (${SA_EMAIL}) and binding WIF..."
if ! gcloud iam service-accounts describe "${SA_EMAIL}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${SA_NAME}" \
    --display-name="GitHub Actions CI/CD Deployer (WIF OIDC)"
else
  echo "    Service account ${SA_EMAIL} already exists, skipping creation."
fi

WIF_POOL_RESOURCE="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL_ID}"
WIF_PROVIDER_RESOURCE="${WIF_POOL_RESOURCE}/providers/${PROVIDER_ID}"

gcloud iam service-accounts add-iam-policy-binding "${SA_EMAIL}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/${WIF_POOL_RESOURCE}/attribute.repository/${GITHUB_REPO}" \
  >/dev/null

echo "==> 5/5 Granting Terraform & CI/CD IAM roles to ${SA_EMAIL}..."
# Remote state bucket access
gcloud storage buckets add-iam-policy-binding "gs://${TF_STATE_BUCKET}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/storage.objectAdmin" \
  >/dev/null

# Project roles required for Terraform (Cloud Run, AR, Firestore, SAs) + CI/CD deploys & RAG ingestion
ROLES=(
  "roles/serviceusage.serviceUsageAdmin"
  "roles/run.admin"
  "roles/artifactregistry.admin"
  "roles/datastore.owner"
  "roles/aiplatform.user"
  "roles/iam.serviceAccountAdmin"
  "roles/iam.serviceAccountUser"
  "roles/resourcemanager.projectIamAdmin"
)

for ROLE in "${ROLES[@]}"; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="${ROLE}" \
    --condition=None \
    >/dev/null
done

echo ""
echo "============================================================================="
echo "Bootstrap complete! Add these values in GitHub:"
echo "  Repository -> Settings -> Secrets and variables -> Actions"
echo "============================================================================="
echo ""
echo "Variables:"
echo "  GCP_PROJECT_ID       = ${PROJECT_ID}"
echo "  GCP_REGION           = ${REGION}"
echo "  GCP_TF_STATE_BUCKET  = ${TF_STATE_BUCKET}"
echo ""
echo "Secrets:"
echo "  GCP_WORKLOAD_IDENTITY_PROVIDER = ${WIF_PROVIDER_RESOURCE}"
echo "  GCP_SERVICE_ACCOUNT            = ${SA_EMAIL}"
echo ""
echo "Local Terraform init command:"
echo "  cd infra/terraform"
echo "  terraform init -backend-config=\"bucket=${TF_STATE_BUCKET}\" -backend-config=\"prefix=portfolio/prod\""
echo "============================================================================="
