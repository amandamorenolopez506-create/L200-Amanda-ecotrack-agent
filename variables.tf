variable "project_id" {
  description = "Google Cloud project ID where EcoTrack infrastructure will be provisioned."
  type        = string
  default     = "your-gcp-project-id"
}

variable "region" {
  description = "Google Cloud region for Cloud Run and Secret Manager replication."
  type        = string
  default     = "us-central1"
}

variable "service_name" {
  description = "Cloud Run service name for the EcoTrack Sustainability Agent."
  type        = string
  default     = "ecotrack-sustainability-agent"
}

variable "container_image" {
  description = "Container image URI built for the EcoTrack ADK runtime."
  type        = string
  default     = "us-central1-docker.pkg.dev/your-gcp-project-id/ecotrack/agent:latest"
}

variable "secret_id" {
  description = "Secret Manager ID storing the Gemini API key (populated out-of-band, never in Terraform state)."
  type        = string
  default     = "ecotrack-gemini-api-key"
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud Sensitive Data Protection (Cloud DLP) in addition to local PII redaction."
  type        = bool
  default     = true
}

variable "max_instance_count" {
  description = "Maximum Cloud Run auto-scaling instances for cost and concurrency protection."
  type        = number
  default     = 5
}
