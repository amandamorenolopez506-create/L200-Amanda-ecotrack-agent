terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.30.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# Enable required Google Cloud services programmatically.
locals {
  required_apis = toset([
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "aiplatform.googleapis.com",
    "cloudtrace.googleapis.com",
    "logging.googleapis.com",
    "dlp.googleapis.com",
  ])
}

resource "google_project_service" "ecotrack_apis" {
  for_each           = local.required_apis
  service            = each.value
  disable_on_destroy = false
}

# Least-privilege dedicated service account for the EcoTrack agent runtime.
resource "google_service_account" "ecotrack_agent" {
  account_id   = "ecotrack-agent-sa"
  display_name = "EcoTrack Sustainability Agent Runtime SA"
  description  = "Least-privilege runtime identity for EcoTrack ADK multi-agent service."
}

# Secret Manager secret container (version material is injected out-of-band via CI/gcloud, never hardcoded).
resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = var.secret_id

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }

  depends_on = [google_project_service.ecotrack_apis]
}

resource "google_secret_manager_secret_iam_member" "agent_secret_accessor" {
  secret_id = google_secret_manager_secret.gemini_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.ecotrack_agent.email}"
}

# Runtime IAM bindings for Vertex AI / Gemini, Cloud Trace, Cloud Logging, and Cloud DLP.
locals {
  runtime_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudtrace.agent",
    "roles/logging.logWriter",
    "roles/dlp.user",
  ])
}

resource "google_project_iam_member" "agent_runtime_roles" {
  for_each = local.runtime_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.ecotrack_agent.email}"
}

# Cloud Run v2 runtime hosting the EcoTrack ADK agent with Secret Manager env injection and OTel telemetry.
resource "google_cloud_run_v2_service" "ecotrack_service" {
  name     = var.service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.ecotrack_agent.email

    scaling {
      min_instance_count = 0
      max_instance_count = var.max_instance_count
    }

    containers {
      image = var.container_image

      env {
        name  = "GCP_PROJECT_ID"
        value = var.project_id
      }

      env {
        name  = "ECOTRACK_SECRET_ID"
        value = var.secret_id
      }

      env {
        name  = "ECOTRACK_ENABLE_CLOUD_DLP"
        value = var.enable_cloud_dlp ? "1" : "0"
      }

      env {
        name  = "OTEL_SERVICE_NAME"
        value = var.service_name
      }

      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.gemini_api_key.secret_id
            version = "latest"
          }
        }
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
      }
    }
  }

  depends_on = [
    google_project_service.ecotrack_apis,
    google_secret_manager_secret_iam_member.agent_secret_accessor,
  ]
}

# Log-based metric tracking Human-in-the-Loop pauses and guardrail blocks for AgentOps alerting.
resource "google_logging_metric" "ecotrack_guardrail_events" {
  name        = "ecotrack_guardrail_and_hitl_events"
  description = "Counts structured JSON guardrail blocks and HITL approval pauses emitted by EcoTrack."
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.service_name}\" AND (jsonPayload.event=\"guardrail_blocked_prompt\" OR jsonPayload.event=\"hitl_approval_requested\")"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }

  depends_on = [google_project_service.ecotrack_apis]
}

output "cloud_run_service_url" {
  description = "Deployed EcoTrack Cloud Run service URL."
  value       = google_cloud_run_v2_service.ecotrack_service.uri
}

output "service_account_email" {
  description = "Least-privilege service account attached to EcoTrack."
  value       = google_service_account.ecotrack_agent.email
}

output "secret_resource_name" {
  description = "Secret Manager resource path for out-of-band API key injection."
  value       = google_secret_manager_secret.gemini_api_key.name
}
