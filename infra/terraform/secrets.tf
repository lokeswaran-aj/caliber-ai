resource "random_password" "better_auth_secret" {
  length  = 48
  special = false
}

resource "random_password" "internal_api_secret" {
  length  = 48
  special = false
}

# --- Terraform-managed runtime secrets ---

resource "google_secret_manager_secret" "database_url" {
  project   = var.project_id
  secret_id = "${local.prefix}-database-url"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_version" "database_url" {
  secret = google_secret_manager_secret.database_url.id
  secret_data = format(
    "postgresql://%s:%s@/%s?host=/cloudsql/%s",
    google_sql_user.app.name,
    random_password.db_password.result,
    google_sql_database.app.name,
    google_sql_database_instance.postgres.connection_name,
  )
}

resource "google_secret_manager_secret" "better_auth_secret" {
  project   = var.project_id
  secret_id = "${local.prefix}-better-auth-secret"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_version" "better_auth_secret" {
  secret      = google_secret_manager_secret.better_auth_secret.id
  secret_data = random_password.better_auth_secret.result
}

resource "google_secret_manager_secret" "redis_url" {
  project   = var.project_id
  secret_id = "${local.prefix}-redis-url"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_version" "redis_url" {
  secret = google_secret_manager_secret.redis_url.id
  secret_data = format(
    "redis://:%s@%s:%d/0",
    google_redis_instance.queue.auth_string,
    google_redis_instance.queue.host,
    google_redis_instance.queue.port,
  )
}

resource "google_secret_manager_secret" "internal_api_secret" {
  project   = var.project_id
  secret_id = "${local.prefix}-internal-api-secret"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_version" "internal_api_secret" {
  secret      = google_secret_manager_secret.internal_api_secret.id
  secret_data = random_password.internal_api_secret.result
}

# --- External provider secret shells (values added out-of-band via gcloud so keys never enter tfstate) ---

resource "google_secret_manager_secret" "sarvam_api_key" {
  project   = var.project_id
  secret_id = "${local.prefix}-sarvam-api-key"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "livekit_url" {
  project   = var.project_id
  secret_id = "${local.prefix}-livekit-url"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "livekit_api_key" {
  project   = var.project_id
  secret_id = "${local.prefix}-livekit-api-key"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "livekit_api_secret" {
  project   = var.project_id
  secret_id = "${local.prefix}-livekit-api-secret"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret" "firecrawl_api_key" {
  project   = var.project_id
  secret_id = "${local.prefix}-firecrawl-api-key"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}
