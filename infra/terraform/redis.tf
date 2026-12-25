# --- Cloud Memorystore for Redis (ARQ Background Job Queue) ---

resource "google_redis_instance" "queue" {
  project            = var.project_id
  name               = "${local.prefix}-redis"
  display_name       = "Caliber AI Queue (${var.environment})"
  tier               = var.redis_tier
  memory_size_gb     = var.redis_memory_size_gb
  region             = var.region
  redis_version      = "REDIS_7_0"
  authorized_network = "projects/${var.project_id}/global/networks/default"
  connect_mode       = "DIRECT_PEERING"
  auth_enabled       = true
  labels             = local.labels

  depends_on = [google_project_service.required]
}
