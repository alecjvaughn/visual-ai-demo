# This file manages the Google Cloud Platform resources for the application.

# 1. Define the Service Account for the Cloud Run service
resource "google_service_account" "app_service_identity" {
  project      = "aleclabs-website"
  account_id   = "visual-ai-bbc-sa" # sa = service account
  display_name = "Visual AI BBC Service Account"
  description  = "Identity for the Cloud Run service to access required GCP resources."
}

# 2. Grant the Service Account permission to access the specific secret
resource "google_secret_manager_secret_iam_member" "gemini_api_key_accessor" {
  project   = "aleclabs-website"
  secret_id = "gemini-api-key"
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.app_service_identity.email}"

  # This ensures the service account is created before the permission is granted
  depends_on = [google_service_account.app_service_identity]
}

# 3. Grant the Service Account the necessary roles to be used by Cloud Run
#    This is a prerequisite for deploying the service.
resource "google_project_iam_member" "cloud_run_agent" {
  project = "aleclabs-website"
  role    = "roles/run.serviceAgent" # Allows the service to manage its own resources
  member  = "serviceAccount:${google_service_account.app_service_identity.email}"
}
