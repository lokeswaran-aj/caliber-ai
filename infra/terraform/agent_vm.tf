data "google_compute_image" "cos" {
  family  = "cos-stable"
  project = "cos-cloud"
}

locals {
  agent_user_data = templatefile("${path.module}/templates/agent-cloud-init.yaml.tftpl", {
    project_id                 = var.project_id
    region                     = var.region
    agent_image                = local.agent_image
    sarvam_tts_speaker         = var.sarvam_tts_speaker
    api_base_url               = local.api_run_url
    livekit_agent_name         = "caliber-interviewer"
    reconnect_grace_seconds    = "60"
    sarvam_api_key_secret      = google_secret_manager_secret.sarvam_api_key.secret_id
    livekit_url_secret         = google_secret_manager_secret.livekit_url.secret_id
    livekit_api_key_secret     = google_secret_manager_secret.livekit_api_key.secret_id
    livekit_api_secret_secret  = google_secret_manager_secret.livekit_api_secret.secret_id
    internal_api_secret_secret = google_secret_manager_secret.internal_api_secret.secret_id
  })
}

# Forces clean VM replacement whenever the deployed agent image tag or cloud-init changes.
resource "terraform_data" "agent_rollout" {
  count = var.deploy_services ? 1 : 0
  input = sha256(local.agent_user_data)
}

resource "google_compute_instance" "agent" {
  count = var.deploy_services ? 1 : 0

  project      = var.project_id
  name         = "${local.prefix}-agent"
  machine_type = var.agent_machine_type
  zone         = var.zone
  tags         = ["${local.prefix}-agent"]
  labels       = local.labels

  boot_disk {
    initialize_params {
      image = data.google_compute_image.cos.self_link
      size  = 20
      type  = "pd-balanced"
    }
  }

  # Ephemeral external IP allows direct outbound WebRTC UDP + WebSocket connections to
  # LiveKit Cloud and Sarvam AI. Tag-scoped firewall rules below block public SSH and
  # allow SSH exclusively via Google Identity-Aware Proxy (IAP).
  network_interface {
    network = "default"
    access_config {}
  }

  metadata = {
    google-logging-enabled    = "true"
    google-monitoring-enabled = "true"
    user-data                 = local.agent_user_data
  }

  service_account {
    email = google_service_account.agent.email
    # Full OAuth scope restricted by least-privilege IAM roles on the service account.
    scopes = ["cloud-platform"]
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  allow_stopping_for_update = true

  lifecycle {
    replace_triggered_by = [terraform_data.agent_rollout[0]]
    # Do not recreate the VM solely because Google published a newer cos-stable patch image.
    ignore_changes = [boot_disk[0].initialize_params[0].image]
  }

  depends_on = [
    google_project_service.required,
    google_artifact_registry_repository_iam_member.agent_ar_reader,
    google_project_iam_member.agent_log_writer,
    google_project_iam_member.agent_metric_writer,
    google_secret_manager_secret_iam_member.agent_sarvam_api_key,
    google_secret_manager_secret_iam_member.agent_livekit_url,
    google_secret_manager_secret_iam_member.agent_livekit_api_key,
    google_secret_manager_secret_iam_member.agent_livekit_api_secret,
    google_secret_manager_secret_iam_member.agent_internal_api_secret,
    google_secret_manager_secret_version.internal_api_secret,
  ]
}

# Restrict SSH on the agent VM to Google IAP only (overrides default-allow-ssh at priority 65534
# exclusively for this environment's network tag, leaving unrelated VMs untouched).
resource "google_compute_firewall" "agent_allow_iap_ssh" {
  count = var.deploy_services ? 1 : 0

  project       = var.project_id
  name          = "${local.prefix}-agent-allow-iap-ssh"
  network       = "default"
  direction     = "INGRESS"
  priority      = 890
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["${local.prefix}-agent"]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  depends_on = [google_project_service.required]
}

resource "google_compute_firewall" "agent_deny_public_ssh" {
  count = var.deploy_services ? 1 : 0

  project       = var.project_id
  name          = "${local.prefix}-agent-deny-public-ssh"
  network       = "default"
  direction     = "INGRESS"
  priority      = 900
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["${local.prefix}-agent"]

  deny {
    protocol = "tcp"
    ports    = ["22"]
  }

  depends_on = [google_project_service.required]
}
