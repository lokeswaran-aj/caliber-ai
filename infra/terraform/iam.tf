# --- Dedicated least-privilege Service Accounts ---

resource "google_service_account" "web" {
  project      = var.project_id
  account_id   = "${local.prefix}-web"
  display_name = "Caliber AI Web (${var.environment})"
  depends_on   = [google_project_service.required]
}

resource "google_service_account" "api" {
  project      = var.project_id
  account_id   = "${local.prefix}-api"
  display_name = "Caliber AI API (${var.environment})"
  depends_on   = [google_project_service.required]
}

resource "google_service_account" "agent" {
  project      = var.project_id
  account_id   = "${local.prefix}-agent"
  display_name = "Caliber AI Voice Agent (${var.environment})"
  depends_on   = [google_project_service.required]
}

# --- Cloud SQL Client permissions (web + api only; agent never touches Postgres) ---

resource "google_project_iam_member" "web_cloudsql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.web.email}"
}

resource "google_project_iam_member" "api_cloudsql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.api.email}"
}

# --- Agent VM permissions (Artifact Registry pull + Cloud Logging & Monitoring) ---

resource "google_artifact_registry_repository_iam_member" "agent_ar_reader" {
  project    = var.project_id
  location   = google_artifact_registry_repository.repo.location
  repository = google_artifact_registry_repository.repo.name
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_project_iam_member" "agent_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_project_iam_member" "agent_metric_writer" {
  project = var.project_id
  role    = "roles/monitoring.metricWriter"
  member  = "serviceAccount:${google_service_account.agent.email}"
}

# --- Scoped Secret Manager accessor bindings ---

resource "google_secret_manager_secret_iam_member" "web_database_url" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.database_url.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.web.email}"
}

resource "google_secret_manager_secret_iam_member" "web_better_auth_secret" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.better_auth_secret.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.web.email}"
}

resource "google_secret_manager_secret_iam_member" "api_database_url" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.database_url.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"
}

resource "google_secret_manager_secret_iam_member" "agent_sarvam_api_key" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.sarvam_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_secret_manager_secret_iam_member" "agent_livekit_url" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.livekit_url.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_secret_manager_secret_iam_member" "agent_livekit_api_key" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.livekit_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_secret_manager_secret_iam_member" "agent_livekit_api_secret" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.livekit_api_secret.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent.email}"
}
