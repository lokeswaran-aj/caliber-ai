data "google_project" "current" {
  project_id = var.project_id
}

locals {
  prefix = "${var.name_prefix}-${var.environment}"

  labels = {
    app         = "caliber-ai"
    environment = var.environment
    managed_by  = "terraform"
  }

  web_service_name = "${local.prefix}-web"
  api_service_name = "${local.prefix}-api"
  worker_pool_name = "${local.prefix}-worker"

  # Cloud Run deterministic URLs eliminate circular dependencies between web and API
  # and act as fallback URLs when custom domains are not configured.
  web_run_url = "https://${local.web_service_name}-${data.google_project.current.number}.${var.region}.run.app"
  api_run_url = "https://${local.api_service_name}-${data.google_project.current.number}.${var.region}.run.app"

  web_url = var.web_domain != "" ? "https://${var.web_domain}" : local.web_run_url
  api_url = var.api_domain != "" ? "https://${var.api_domain}" : local.api_run_url

  custom_domains     = compact([var.web_domain, var.api_domain])
  has_custom_domains = length(local.custom_domains) > 0

  cors_origins = join(",", distinct(compact(concat([local.web_url], var.extra_cors_origins))))

  artifact_repo_url = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.repo.repository_id}"

  web_image         = var.web_image != "" ? var.web_image : "${local.artifact_repo_url}/web:${var.image_tag}"
  web_migrate_image = var.web_migrate_image != "" ? var.web_migrate_image : "${local.artifact_repo_url}/web-migrate:${var.image_tag}"
  api_image         = var.api_image != "" ? var.api_image : "${local.artifact_repo_url}/api:${var.image_tag}"
  agent_image       = var.agent_image != "" ? var.agent_image : "${local.artifact_repo_url}/agent:${var.image_tag}"
}
