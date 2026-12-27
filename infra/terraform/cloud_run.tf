# --- Next.js Web App (Cloud Run v2) ---

resource "google_cloud_run_v2_service" "web" {
  count = var.deploy_services ? 1 : 0

  project             = var.project_id
  name                = local.web_service_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  labels              = local.labels

  template {
    service_account = google_service_account.web.email

    scaling {
      min_instance_count = var.web_min_instances
      max_instance_count = var.web_max_instances
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.postgres.connection_name]
      }
    }

    containers {
      image = local.web_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name  = "BETTER_AUTH_URL"
        value = local.web_url
      }

      # Server-to-server API base URL for Next.js Route Handlers (e.g. authenticated audio proxy).
      env {
        name  = "API_URL"
        value = local.api_run_url
      }

      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.database_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "BETTER_AUTH_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.better_auth_secret.secret_id
            version = "latest"
          }
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      startup_probe {
        initial_delay_seconds = 2
        period_seconds        = 5
        timeout_seconds       = 3
        failure_threshold     = 12
        http_get {
          path = "/"
          port = 8080
        }
      }

      liveness_probe {
        period_seconds    = 30
        timeout_seconds   = 5
        failure_threshold = 3
        http_get {
          path = "/"
          port = 8080
        }
      }
    }
  }

  # Provider v6 populates top-level service scaling alongside template.scaling.
  lifecycle {
    ignore_changes = [scaling]
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.web_cloudsql,
    google_secret_manager_secret_iam_member.web_database_url,
    google_secret_manager_secret_iam_member.web_better_auth_secret,
    google_secret_manager_secret_version.database_url,
    google_secret_manager_secret_version.better_auth_secret,
    google_sql_database.app,
    google_sql_user.app,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "web_public" {
  count = var.deploy_services && var.allow_public_access ? 1 : 0

  project  = var.project_id
  location = google_cloud_run_v2_service.web[0].location
  name     = google_cloud_run_v2_service.web[0].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# --- FastAPI Backend (Cloud Run v2) ---

resource "google_cloud_run_v2_service" "api" {
  count = var.deploy_services ? 1 : 0

  project             = var.project_id
  name                = local.api_service_name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  labels              = local.labels

  template {
    service_account = google_service_account.api.email

    scaling {
      min_instance_count = var.api_min_instances
      max_instance_count = var.api_max_instances
    }

    # Direct VPC egress routes RFC 1918 traffic (Memorystore Redis) over default VPC
    # while keeping public internet egress (JWKS, GCS) direct without Cloud NAT.
    vpc_access {
      network_interfaces {
        network    = "default"
        subnetwork = "default"
      }
      egress = "PRIVATE_RANGES_ONLY"
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.postgres.connection_name]
      }
    }

    containers {
      image = local.api_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      env {
        name  = "BETTER_AUTH_URL"
        value = local.web_url
      }

      # Fetch JWKS directly via the Cloud Run *.run.app URL so API JWT verification
      # stays healthy even while a custom domain SSL certificate is provisioning/rotating.
      env {
        name  = "BETTER_AUTH_JWKS_URL"
        value = "${local.web_run_url}/api/auth/jwks"
      }

      env {
        name  = "API_CORS_ORIGINS"
        value = local.cors_origins
      }

      env {
        name  = "GCS_BUCKET_NAME"
        value = google_storage_bucket.uploads.name
      }

      env {
        name  = "LIVEKIT_AGENT_NAME"
        value = "caliber-interviewer"
      }

      env {
        name  = "LIVEKIT_AGENT_DEPLOYMENT"
        value = ""
      }

      env {
        name  = "RECONNECT_GRACE_SECONDS"
        value = "60"
      }

      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.database_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "REDIS_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.redis_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "LIVEKIT_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.livekit_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "LIVEKIT_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.livekit_api_key.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "LIVEKIT_API_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.livekit_api_secret.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "INTERNAL_API_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.internal_api_secret.secret_id
            version = "latest"
          }
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      startup_probe {
        initial_delay_seconds = 2
        period_seconds        = 5
        timeout_seconds       = 5
        failure_threshold     = 12
        http_get {
          path = "/health"
          port = 8080
        }
      }

      liveness_probe {
        period_seconds    = 30
        timeout_seconds   = 5
        failure_threshold = 3
        http_get {
          path = "/health"
          port = 8080
        }
      }
    }
  }

  # Provider v6 populates top-level service scaling alongside template.scaling.
  lifecycle {
    ignore_changes = [scaling]
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.api_cloudsql,
    google_storage_bucket_iam_member.api_uploads,
    google_service_account_iam_member.api_self_sign_blob,
    google_secret_manager_secret_iam_member.api_database_url,
    google_secret_manager_secret_iam_member.api_redis_url,
    google_secret_manager_secret_iam_member.api_livekit_url,
    google_secret_manager_secret_iam_member.api_livekit_api_key,
    google_secret_manager_secret_iam_member.api_livekit_api_secret,
    google_secret_manager_secret_iam_member.api_internal_api_secret,
    google_secret_manager_secret_version.database_url,
    google_secret_manager_secret_version.redis_url,
    google_secret_manager_secret_version.internal_api_secret,
    google_sql_database.app,
    google_sql_user.app,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "api_public" {
  count = var.deploy_services && var.allow_public_access ? 1 : 0

  project  = var.project_id
  location = google_cloud_run_v2_service.api[0].location
  name     = google_cloud_run_v2_service.api[0].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# --- ARQ Background Worker Pool (Cloud Run v2 Worker Pool) ---

resource "google_cloud_run_v2_worker_pool" "worker" {
  count = var.deploy_services ? 1 : 0

  project             = var.project_id
  name                = local.worker_pool_name
  location            = var.region
  deletion_protection = false
  labels              = local.labels

  scaling {
    scaling_mode          = "MANUAL"
    manual_instance_count = var.worker_instances
  }

  template {
    service_account = google_service_account.worker.email

    # Direct VPC egress reaches Memorystore Redis over default VPC while Sarvam,
    # Firecrawl, and GCS stay on direct public internet egress (no Cloud NAT needed).
    vpc_access {
      network_interfaces {
        network    = "default"
        subnetwork = "default"
      }
      egress = "PRIVATE_RANGES_ONLY"
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.postgres.connection_name]
      }
    }

    containers {
      image   = local.api_image
      command = ["arq"]
      args    = ["caliber_api.worker.WorkerSettings"]

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
      }

      env {
        name  = "GCS_BUCKET_NAME"
        value = google_storage_bucket.uploads.name
      }

      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.database_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "REDIS_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.redis_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "SARVAM_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.sarvam_api_key.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "FIRECRAWL_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.firecrawl_api_key.secret_id
            version = "latest"
          }
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }
    }
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.worker_cloudsql,
    google_storage_bucket_iam_member.worker_uploads,
    google_secret_manager_secret_iam_member.worker_database_url,
    google_secret_manager_secret_iam_member.worker_redis_url,
    google_secret_manager_secret_iam_member.worker_sarvam_api_key,
    google_secret_manager_secret_iam_member.worker_firecrawl_api_key,
    google_secret_manager_secret_version.database_url,
    google_secret_manager_secret_version.redis_url,
    google_sql_database.app,
    google_sql_user.app,
  ]
}

# --- Database Migration Cloud Run Jobs (run Better Auth first, then Alembic) ---

resource "google_cloud_run_v2_job" "migrate_auth" {
  count = var.deploy_services ? 1 : 0

  project             = var.project_id
  name                = "${local.prefix}-migrate-auth"
  location            = var.region
  deletion_protection = false
  labels              = local.labels

  template {
    task_count = 1
    template {
      service_account = google_service_account.web.email
      max_retries     = 1
      timeout         = "300s"

      volumes {
        name = "cloudsql"
        cloud_sql_instance {
          instances = [google_sql_database_instance.postgres.connection_name]
        }
      }

      containers {
        image = local.web_migrate_image

        resources {
          limits = {
            cpu    = "1"
            memory = "1Gi"
          }
        }

        env {
          name  = "BETTER_AUTH_URL"
          value = local.web_url
        }

        env {
          name = "DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.database_url.secret_id
              version = "latest"
            }
          }
        }

        env {
          name = "BETTER_AUTH_SECRET"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.better_auth_secret.secret_id
              version = "latest"
            }
          }
        }

        volume_mounts {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }
      }
    }
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.web_cloudsql,
    google_secret_manager_secret_iam_member.web_database_url,
    google_secret_manager_secret_iam_member.web_better_auth_secret,
    google_secret_manager_secret_version.database_url,
    google_secret_manager_secret_version.better_auth_secret,
    google_sql_database.app,
    google_sql_user.app,
  ]
}

resource "google_cloud_run_v2_job" "migrate_api" {
  count = var.deploy_services ? 1 : 0

  project             = var.project_id
  name                = "${local.prefix}-migrate-api"
  location            = var.region
  deletion_protection = false
  labels              = local.labels

  template {
    task_count = 1
    template {
      service_account = google_service_account.api.email
      max_retries     = 1
      timeout         = "300s"

      volumes {
        name = "cloudsql"
        cloud_sql_instance {
          instances = [google_sql_database_instance.postgres.connection_name]
        }
      }

      containers {
        image   = local.api_image
        command = ["alembic"]
        args    = ["-c", "/app/apps/api/alembic.ini", "upgrade", "head"]

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
        }

        env {
          name  = "BETTER_AUTH_URL"
          value = local.web_url
        }

        env {
          name  = "API_CORS_ORIGINS"
          value = local.cors_origins
        }

        env {
          name = "DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.database_url.secret_id
              version = "latest"
            }
          }
        }

        volume_mounts {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }
      }
    }
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.api_cloudsql,
    google_secret_manager_secret_iam_member.api_database_url,
    google_secret_manager_secret_version.database_url,
    google_sql_database.app,
    google_sql_user.app,
  ]
}

# --- Optional Custom Domains via Global External Application Load Balancer ---
# Cloud Run Domain Mapping is not supported in asia-south1 (GCP returns HTTP 501).
# A Global External Application Load Balancer with Serverless NEGs and a Google-managed
# SSL certificate works in every region, requires no Google Search Console verification,
# and routes both web_domain and api_domain through one static IPv4 address (A records).

resource "google_compute_global_address" "custom_domains" {
  count = local.has_custom_domains ? 1 : 0

  project    = var.project_id
  name       = "${local.prefix}-lb-ip"
  ip_version = "IPV4"

  depends_on = [google_project_service.required]
}

resource "google_compute_region_network_endpoint_group" "web" {
  count = var.deploy_services && var.web_domain != "" ? 1 : 0

  project               = var.project_id
  name                  = "${local.prefix}-web-neg"
  network_endpoint_type = "SERVERLESS"
  region                = var.region

  cloud_run {
    service = google_cloud_run_v2_service.web[0].name
  }

  depends_on = [google_cloud_run_v2_service.web]
}

resource "google_compute_region_network_endpoint_group" "api" {
  count = var.deploy_services && var.api_domain != "" ? 1 : 0

  project               = var.project_id
  name                  = "${local.prefix}-api-neg"
  network_endpoint_type = "SERVERLESS"
  region                = var.region

  cloud_run {
    service = google_cloud_run_v2_service.api[0].name
  }

  depends_on = [google_cloud_run_v2_service.api]
}

resource "google_compute_backend_service" "web" {
  count = var.deploy_services && var.web_domain != "" ? 1 : 0

  project               = var.project_id
  name                  = "${local.prefix}-web-backend"
  protocol              = "HTTP"
  port_name             = "http"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  enable_cdn            = false

  backend {
    group = google_compute_region_network_endpoint_group.web[0].id
  }
}

resource "google_compute_backend_service" "api" {
  count = var.deploy_services && var.api_domain != "" ? 1 : 0

  project               = var.project_id
  name                  = "${local.prefix}-api-backend"
  protocol              = "HTTP"
  port_name             = "http"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  enable_cdn            = false

  backend {
    group = google_compute_region_network_endpoint_group.api[0].id
  }
}

resource "google_compute_managed_ssl_certificate" "web" {
  count = var.deploy_services && var.web_domain != "" ? 1 : 0

  project = var.project_id
  name    = "${local.prefix}-web-cert-${substr(md5(var.web_domain), 0, 6)}"

  managed {
    domains = [var.web_domain]
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [google_project_service.required]
}

resource "google_compute_managed_ssl_certificate" "api" {
  count = var.deploy_services && var.api_domain != "" ? 1 : 0

  project = var.project_id
  name    = "${local.prefix}-api-cert-${substr(md5(var.api_domain), 0, 6)}"

  managed {
    domains = [var.api_domain]
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [google_project_service.required]
}

resource "google_compute_url_map" "https" {
  count = var.deploy_services && local.has_custom_domains ? 1 : 0

  project = var.project_id
  name    = "${local.prefix}-https-url-map"
  default_service = (
    var.web_domain != ""
    ? google_compute_backend_service.web[0].id
    : google_compute_backend_service.api[0].id
  )

  dynamic "host_rule" {
    for_each = var.web_domain != "" ? [var.web_domain] : []
    content {
      hosts        = [host_rule.value]
      path_matcher = "web"
    }
  }

  dynamic "path_matcher" {
    for_each = var.web_domain != "" ? [var.web_domain] : []
    content {
      name            = "web"
      default_service = google_compute_backend_service.web[0].id
    }
  }

  dynamic "host_rule" {
    for_each = var.api_domain != "" ? [var.api_domain] : []
    content {
      hosts        = [host_rule.value]
      path_matcher = "api"
    }
  }

  dynamic "path_matcher" {
    for_each = var.api_domain != "" ? [var.api_domain] : []
    content {
      name            = "api"
      default_service = google_compute_backend_service.api[0].id
    }
  }
}

resource "google_compute_target_https_proxy" "custom_domains" {
  count = var.deploy_services && local.has_custom_domains ? 1 : 0

  project = var.project_id
  name    = "${local.prefix}-https-proxy"
  url_map = google_compute_url_map.https[0].id
  ssl_certificates = compact([
    var.web_domain != "" ? google_compute_managed_ssl_certificate.web[0].id : "",
    var.api_domain != "" ? google_compute_managed_ssl_certificate.api[0].id : "",
  ])
}

resource "google_compute_global_forwarding_rule" "https" {
  count = var.deploy_services && local.has_custom_domains ? 1 : 0

  project               = var.project_id
  name                  = "${local.prefix}-https-forwarding-rule"
  ip_protocol           = "TCP"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  port_range            = "443"
  target                = google_compute_target_https_proxy.custom_domains[0].id
  ip_address            = google_compute_global_address.custom_domains[0].id
}

resource "google_compute_url_map" "http_redirect" {
  count = var.deploy_services && local.has_custom_domains ? 1 : 0

  project = var.project_id
  name    = "${local.prefix}-http-redirect-map"

  default_url_redirect {
    https_redirect         = true
    redirect_response_code = "MOVED_PERMANENTLY_DEFAULT"
    strip_query            = false
  }

  depends_on = [google_project_service.required]
}

resource "google_compute_target_http_proxy" "http_redirect" {
  count = var.deploy_services && local.has_custom_domains ? 1 : 0

  project = var.project_id
  name    = "${local.prefix}-http-redirect-proxy"
  url_map = google_compute_url_map.http_redirect[0].id
}

resource "google_compute_global_forwarding_rule" "http_redirect" {
  count = var.deploy_services && local.has_custom_domains ? 1 : 0

  project               = var.project_id
  name                  = "${local.prefix}-http-redirect-rule"
  ip_protocol           = "TCP"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  port_range            = "80"
  target                = google_compute_target_http_proxy.http_redirect[0].id
  ip_address            = google_compute_global_address.custom_domains[0].id
}
