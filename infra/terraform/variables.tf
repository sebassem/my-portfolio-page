variable "project_id" {
  description = "Google Cloud Project ID"
  type        = string
}

variable "region" {
  description = "Primary GCP region for Cloud Run, Artifact Registry, and Embeddings"
  type        = string
  default     = "europe-west1"
}

variable "firestore_location" {
  description = "Location ID for the Cloud Firestore database (e.g. europe-west1 or eur3)"
  type        = string
  default     = "europe-west1"
}

variable "vertex_ai_location" {
  description = "Vertex AI location for Gemini 3.8 / 4 generation models (global recommended for latest models & standard pricing)"
  type        = string
  default     = "global"
}

variable "github_repository" {
  description = "GitHub repository in owner/repo format allowed to authenticate via Workload Identity Federation"
  type        = string
  default     = "sebassem/my-portfolio-page"
}

variable "gemini_model" {
  description = "Primary Vertex AI Gemini model for Stage 2 RAG streaming answers (e.g. gemini-3.8-flash or gemini-4-hydrogen)"
  type        = string
  default     = "gemini-3.8-flash"
}

variable "gemini_classifier_model" {
  description = "Lightweight Vertex AI Gemini model for Stage 1 off-topic classification"
  type        = string
  default     = "gemini-3.5-flash-lite"
}

variable "gemini_thinking_level" {
  description = "Thinking level for Gemini 3.8 / 4 models (LOW, MEDIUM, HIGH)"
  type        = string
  default     = "LOW"
}

variable "embedding_model" {
  description = "Vertex AI embedding model ID (must output 768 dimensions to match the Firestore vector index)"
  type        = string
  default     = "text-embedding-005"
}

variable "rate_limit" {
  description = "SlowAPI rate limit per IP (e.g. 3/day)"
  type        = string
  default     = "3/day"
}

variable "initial_api_image" {
  description = "Initial placeholder image for portfolio-api before CI/CD deploys the built image"
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "initial_web_image" {
  description = "Initial placeholder image for portfolio-web before CI/CD deploys the built image"
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}
