terraform {
  required_version = ">= 1.9.0"

  # Remote state bucket and per-environment prefix are configured via `terraform init -backend-config=...`
  # (defaulted in infra/scripts/deploy.sh & destroy.sh so state persists outside git worktrees).
  backend "gcs" {
    bucket = "caliber-ai-tfstate-saas-template-475718"
    prefix = "caliber-ai/hackathon"
  }

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}
