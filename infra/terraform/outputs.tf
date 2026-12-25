output "web_url" {
  description = "Primary HTTPS URL for the Next.js web application (custom domain if configured, otherwise *.run.app)."
  value       = local.web_url
}

output "api_url" {
  description = "Primary HTTPS URL for the FastAPI backend (custom domain if configured, otherwise *.run.app)."
  value       = local.api_url
}

output "web_run_url" {
  description = "Default Cloud Run *.run.app HTTPS URL for the Next.js web application."
  value       = local.web_run_url
}

output "api_run_url" {
  description = "Default Cloud Run *.run.app HTTPS URL for the FastAPI backend."
  value       = local.api_run_url
}

output "api_health_url" {
  description = "FastAPI live database health check URL."
  value       = "${local.api_url}/health"
}

output "custom_domains_lb_ip" {
  description = "Global static IPv4 address for the Cloud Run HTTPS Load Balancer (point custom domain DNS A records here)."
  value       = local.has_custom_domains ? google_compute_global_address.custom_domains[0].address : null
}

output "custom_domains_ssl_cert_names" {
  description = "Google-managed SSL certificate resource names for custom domains (provisioned independently per domain)."
  value = compact([
    var.deploy_services && var.web_domain != "" ? google_compute_managed_ssl_certificate.web[0].name : "",
    var.deploy_services && var.api_domain != "" ? google_compute_managed_ssl_certificate.api[0].name : "",
  ])
}

output "artifact_registry_url" {
  description = "Artifact Registry Docker repository base path."
  value       = local.artifact_repo_url
}

output "cloud_sql_instance_name" {
  description = "Cloud SQL PostgreSQL 16 instance name."
  value       = google_sql_database_instance.postgres.name
}

output "cloud_sql_connection_name" {
  description = "Cloud SQL connection name used by Cloud Run Unix socket mounts."
  value       = google_sql_database_instance.postgres.connection_name
}

output "migrate_auth_job_name" {
  description = "Cloud Run Job name for Better Auth schema migrations."
  value       = var.deploy_services ? google_cloud_run_v2_job.migrate_auth[0].name : null
}

output "migrate_api_job_name" {
  description = "Cloud Run Job name for Alembic database migrations."
  value       = var.deploy_services ? google_cloud_run_v2_job.migrate_api[0].name : null
}

output "agent_vm_name" {
  description = "Compute Engine VM name running the LiveKit voice agent."
  value       = var.deploy_services ? google_compute_instance.agent[0].name : null
}

output "agent_vm_zone" {
  description = "Compute Engine VM zone."
  value       = var.zone
}

output "uploads_bucket_name" {
  description = "GCS bucket name for resume and job description PDF uploads."
  value       = google_storage_bucket.uploads.name
}

output "redis_instance_name" {
  description = "Cloud Memorystore for Redis instance name backing the ARQ job queue."
  value       = google_redis_instance.queue.name
}

output "worker_pool_name" {
  description = "Cloud Run v2 Worker Pool name running the ARQ background worker."
  value       = var.deploy_services ? google_cloud_run_v2_worker_pool.worker[0].name : null
}

output "external_secret_ids" {
  description = "Secret Manager IDs whose values must be populated via gcloud before starting the worker and voice agent."
  value = {
    sarvam_api_key     = google_secret_manager_secret.sarvam_api_key.secret_id
    firecrawl_api_key  = google_secret_manager_secret.firecrawl_api_key.secret_id
    livekit_url        = google_secret_manager_secret.livekit_url.secret_id
    livekit_api_key    = google_secret_manager_secret.livekit_api_key.secret_id
    livekit_api_secret = google_secret_manager_secret.livekit_api_secret.secret_id
  }
}
