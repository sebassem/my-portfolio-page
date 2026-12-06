# =============================================================================
# Enable Required Google Cloud APIs
# =============================================================================

locals {
  required_apis = toset([
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "aiplatform.googleapis.com",
    "firestore.googleapis.com",
    "iam.googleapis.com",
  ])
}

resource "google_project_service" "apis" {
  for_each           = local.required_apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# =============================================================================
# Artifact Registry (Private Docker Repository with Free-Tier Cleanup Policy)
# =============================================================================

resource "google_artifact_registry_repository" "portfolio" {
  location      = var.region
  repository_id = "portfolio"
  description   = "Container images for seifbassem.com (Astro web + FastAPI AI assistant)"
  format        = "DOCKER"

  cleanup_policies {
    id     = "keep-recent-versions"
    action = "KEEP"
    most_recent_versions {
      keep_count = 5
    }
  }

  cleanup_policies {
    id     = "delete-untagged-old"
    action = "DELETE"
    condition {
      tag_state  = "UNTAGGED"
      older_than = "86400s" # 1 day
    }
  }

  depends_on = [google_project_service.apis]
}

# =============================================================================
# Cloud Firestore (Native Mode) + Vector Search Index
# =============================================================================

resource "google_firestore_database" "default" {
  project     = var.project_id
  name        = "(default)"
  location_id = var.firestore_location
  type        = "FIRESTORE_NATIVE"

  depends_on = [google_project_service.apis]
}

resource "google_firestore_index" "portfolio_chunks_vector" {
  project    = var.project_id
  database   = google_firestore_database.default.name
  collection = "portfolio_chunks"

  fields {
    field_path = "embedding"
    vector_config {
      dimension = 768
      flat {}
    }
  }

  depends_on = [google_firestore_database.default]
}

# =============================================================================
# Runtime Service Accounts (Least Privilege)
# Note: GitHub Actions WIF & github-deployer-sa are managed outside this state
# via ./bootstrap-github.sh so `terraform destroy` never breaks CI/CD auth.
# =============================================================================

resource "google_service_account" "web" {
  account_id   = "portfolio-web-sa"
  display_name = "Portfolio Web (Astro SSR) Cloud Run Service Account"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "api" {
  account_id   = "portfolio-api-sa"
  display_name = "Portfolio AI Assistant API Cloud Run Service Account"
  depends_on   = [google_project_service.apis]
}

# Backend API permissions: Vertex AI + Firestore only
resource "google_project_iam_member" "api_vertex_ai" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "api_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.api.email}"
}

# =============================================================================
# Cloud Run v2: portfolio-api (Private IAM-Only FastAPI Backend)
# =============================================================================

resource "google_cloud_run_v2_service" "api" {
  name                = "portfolio-api"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # Enforced via IAM (no allUsers invoker)
  deletion_protection = false

  template {
    service_account = google_service_account.api.email

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    containers {
      image = var.initial_api_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name  = "GCP_PROJECT_ID"
        value = var.project_id
      }
      env {
        name  = "VERTEX_AI_LOCATION"
        value = var.vertex_ai_location
      }
      env {
        name  = "EMBEDDING_LOCATION"
        value = var.region
      }
      env {
        name  = "GEMINI_MODEL"
        value = var.gemini_model
      }
      env {
        name  = "GEMINI_CLASSIFIER_MODEL"
        value = var.gemini_classifier_model
      }
      env {
        name  = "GEMINI_THINKING_LEVEL"
        value = var.gemini_thinking_level
      }
      env {
        name  = "EMBEDDING_MODEL"
        value = var.embedding_model
      }
      env {
        name  = "RATE_LIMIT"
        value = var.rate_limit
      }
      env {
        name  = "GLOBAL_DAILY_LIMIT"
        value = tostring(var.global_daily_limit)
      }
      env {
        name  = "FIRESTORE_DATABASE"
        value = google_firestore_database.default.name
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      client,
      client_version,
    ]
  }

  depends_on = [
    google_project_service.apis,
    google_firestore_index.portfolio_chunks_vector,
  ]
}

# Only portfolio-web-sa is allowed to invoke portfolio-api (Zero Trust)
resource "google_cloud_run_v2_service_iam_member" "api_invoker_web" {
  project  = var.project_id
  location = google_cloud_run_v2_service.api.location
  name     = google_cloud_run_v2_service.api.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.web.email}"
}

# =============================================================================
# Cloud Run v2: portfolio-web (Public Astro 5 SSR Frontend)
# =============================================================================

resource "google_cloud_run_v2_service" "web" {
  name                = "portfolio-web"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account = google_service_account.web.email

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }

    containers {
      image = var.initial_web_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name  = "AI_API_URL"
        value = google_cloud_run_v2_service.api.uri
      }
      env {
        name  = "HOST"
        value = "0.0.0.0"
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      client,
      client_version,
    ]
  }

  depends_on = [google_cloud_run_v2_service.api]
}

# Public access to the Astro frontend (Cloudflare proxies traffic here)
resource "google_cloud_run_v2_service_iam_member" "web_public_invoker" {
  project  = var.project_id
  location = google_cloud_run_v2_service.web.location
  name     = google_cloud_run_v2_service.web.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}
