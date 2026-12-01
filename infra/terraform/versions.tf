terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  # Optional: Configure a GCS bucket for remote state once created:
  # backend "gcs" {
  #   bucket = "<your-terraform-state-bucket>"
  #   prefix = "portfolio/prod"
  # }
}

provider "google" {
  project = var.project_id
  region  = var.region
}
