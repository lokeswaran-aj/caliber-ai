# --- GCS Bucket for Resume/JD PDFs and Private Interview Voice Recordings ---

resource "google_storage_bucket" "uploads" {
  project                     = var.project_id
  name                        = "${local.prefix}-uploads-${var.project_id}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  # Protect production voice recordings from accidental bucket destruction.
  force_destroy = var.environment != "prod"
  labels        = local.labels

  lifecycle_rule {
    condition {
      age = 1
    }
    action {
      type = "AbortIncompleteMultipartUpload"
    }
  }

  # Expire unreferenced or aged voice recordings & spoken debriefs after 90 days (DPDP retention).
  lifecycle_rule {
    condition {
      age            = 90
      matches_prefix = ["recordings/", "debriefs/"]
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.required]
}
