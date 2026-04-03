terraform {
  required_providers {
    docker = {
      source  = "kreuzwerker/docker" # The standard provider for local Docker
      version = "~> 3.6.2"
    }
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "docker" {
  host = "unix:///Users/alecjvaughn/.colima/default/docker.sock" # Adjust for Windows if necessary
}

provider "google" {
  project = "aleclabs-website"
  # This provider will use your authenticated gcloud CLI credentials
  # (`gcloud auth application-default login`)
}
