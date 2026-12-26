# --- GCS Bucket for Resume & Job Description PDF Uploads ---

resource "google_storage_bucket" "uploads" {
  project                     = var.project_id
  name                        = "${local.prefix}-uploads-${var.project_id}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = local.labels

  lifecycle_rule {
    condition {
      age = 1
    }
    action {
      type = "AbortIncompleteMultipartUpload"
    }
  }

  depends_on = [google_project_service.required]
}
