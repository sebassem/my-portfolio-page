output "portfolio_web_url" {
  description = "Public Cloud Run URL for portfolio-web (test here before DNS cutover)"
  value       = google_cloud_run_v2_service.web.uri
}

output "portfolio_api_url" {
  description = "Private IAM-only Cloud Run URL for portfolio-api"
  value       = google_cloud_run_v2_service.api.uri
}

output "artifact_registry_url" {
  description = "Artifact Registry Docker repository URL"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.portfolio.repository_id}"
}

output "workload_identity_provider" {
  description = "Set this as GitHub Actions secret GCP_WORKLOAD_IDENTITY_PROVIDER"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "github_deployer_service_account" {
  description = "Set this as GitHub Actions secret GCP_SERVICE_ACCOUNT"
  value       = google_service_account.github_deployer.email
}
