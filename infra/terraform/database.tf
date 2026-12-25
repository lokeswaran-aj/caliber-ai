# Random suffix avoids GCP's 7-day Cloud SQL instance name reservation after destroy.
resource "random_id" "db_suffix" {
  byte_length = 3
}

# Alphanumeric password avoids URL-encoding ambiguity across pg, psycopg3, and Alembic.
resource "random_password" "db_password" {
  length  = 32
  special = false
}

resource "google_sql_database_instance" "postgres" {
  project             = var.project_id
  name                = "${local.prefix}-pg-${random_id.db_suffix.hex}"
  region              = var.region
  database_version    = "POSTGRES_16"
  deletion_protection = var.db_deletion_protection

  settings {
    tier              = var.db_tier
    edition           = "ENTERPRISE"
    availability_type = "ZONAL"
    disk_type         = "PD_SSD"
    disk_size         = 10
    disk_autoresize   = true

    # Zero authorized networks: direct TCP from the internet is blocked; Cloud Run connects
    # via the IAM-authenticated Cloud SQL Auth Proxy Unix socket (/cloudsql/<connection_name>).
    ip_configuration {
      ipv4_enabled = true
    }

    backup_configuration {
      enabled = var.db_backups_enabled
    }

    user_labels = local.labels
  }

  depends_on = [google_project_service.required]
}

resource "google_sql_database" "app" {
  project         = var.project_id
  name            = "caliber_ai"
  instance        = google_sql_database_instance.postgres.name
  deletion_policy = "ABANDON"
}

resource "google_sql_user" "app" {
  project         = var.project_id
  name            = "caliber"
  instance        = google_sql_database_instance.postgres.name
  password        = random_password.db_password.result
  deletion_policy = "ABANDON"
}
