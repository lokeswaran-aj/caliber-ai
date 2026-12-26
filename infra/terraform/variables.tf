variable "project_id" {
  description = "GCP project ID to deploy Caliber AI into."
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run, Cloud SQL, Artifact Registry, and networking."
  type        = string
  default     = "asia-south1"
}

variable "zone" {
  description = "GCP compute zone for the LiveKit voice agent VM (must belong to region)."
  type        = string
  default     = "asia-south1-a"
}

variable "name_prefix" {
  description = "Short resource prefix shared across all Caliber AI resources."
  type        = string
  default     = "caliber"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,10}$", var.name_prefix))
    error_message = "name_prefix must be 2-11 lowercase alphanumeric/hyphen characters starting with a letter."
  }
}

variable "environment" {
  description = "Environment name (e.g., hackathon, dev, staging, prod). Used to isolate resources."
  type        = string
  default     = "hackathon"

  validation {
    condition     = can(regex("^[a-z0-9-]{1,10}$", var.environment))
    error_message = "environment must be 1-10 lowercase alphanumeric/hyphen characters."
  }
}

variable "deploy_services" {
  description = "Set to false during initial bootstrap to create Artifact Registry and Secret Manager shells before pushing images and secrets."
  type        = bool
  default     = true
}

variable "image_tag" {
  description = "Container image tag deployed to Cloud Run and the LiveKit agent VM."
  type        = string
  default     = "latest"
}

variable "web_image" {
  description = "Optional full container image URI override for apps/web."
  type        = string
  default     = ""
}

variable "web_migrate_image" {
  description = "Optional full container image URI override for Better Auth migrations."
  type        = string
  default     = ""
}

variable "api_image" {
  description = "Optional full container image URI override for apps/api."
  type        = string
  default     = ""
}

variable "agent_image" {
  description = "Optional full container image URI override for apps/agent."
  type        = string
  default     = ""
}

variable "db_tier" {
  description = "Cloud SQL machine tier for PostgreSQL 16 (e.g., db-custom-1-3840 or db-f1-micro)."
  type        = string
  default     = "db-custom-1-3840"
}

variable "db_deletion_protection" {
  description = "Enable Cloud SQL deletion protection. Keep false for fast hackathon teardown."
  type        = bool
  default     = false
}

variable "db_backups_enabled" {
  description = "Enable automated Cloud SQL backups. Keep false for ephemeral hackathon environments."
  type        = bool
  default     = false
}

variable "web_min_instances" {
  description = "Minimum Cloud Run instances for apps/web (1 avoids cold starts during demos)."
  type        = number
  default     = 1
}

variable "web_max_instances" {
  description = "Maximum Cloud Run instances for apps/web."
  type        = number
  default     = 2
}

variable "api_min_instances" {
  description = "Minimum Cloud Run instances for apps/api (1 avoids cold starts during demos)."
  type        = number
  default     = 1
}

variable "api_max_instances" {
  description = "Maximum Cloud Run instances for apps/api."
  type        = number
  default     = 2
}

variable "worker_instances" {
  description = "Manual instance count for the Cloud Run ARQ background worker pool."
  type        = number
  default     = 1
}

variable "redis_tier" {
  description = "Cloud Memorystore for Redis tier (BASIC for hackathon, STANDARD_HA for production)."
  type        = string
  default     = "BASIC"
}

variable "redis_memory_size_gb" {
  description = "Cloud Memorystore for Redis memory size in GiB."
  type        = number
  default     = 1
}

variable "agent_machine_type" {
  description = "Compute Engine machine type for apps/agent (non-burstable CPU recommended for Silero VAD + v1-mini)."
  type        = string
  default     = "n2-standard-2"
}

variable "sarvam_tts_speaker" {
  description = "Optional Sarvam Bulbul TTS speaker override for apps/agent (empty uses server.py default)."
  type        = string
  default     = ""
}

variable "extra_cors_origins" {
  description = "Optional extra origins allowed by FastAPI CORS in addition to the deployed web URL."
  type        = list(string)
  default     = []
}

variable "allow_public_access" {
  description = "Allow unauthenticated HTTPS access to web and API Cloud Run services."
  type        = bool
  default     = true
}

variable "web_domain" {
  description = "Optional custom domain mapped to apps/web on Cloud Run (e.g., caliber.lokes.dev). Leave empty to use the default *.run.app URL."
  type        = string
  default     = ""
}

variable "api_domain" {
  description = "Optional custom domain mapped to apps/api on Cloud Run (e.g., caliber.backend.lokes.dev). Leave empty to use the default *.run.app URL."
  type        = string
  default     = ""
}
