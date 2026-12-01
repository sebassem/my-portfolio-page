terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  # Configured via -backend-config="bucket=<GCP_TF_STATE_BUCKET>" -backend-config="prefix=portfolio/prod"
  # Create the bucket once using ./bootstrap-github.sh
  backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region
}
