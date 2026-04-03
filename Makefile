# Variables
TF_DIR := infrastructure
APP_NAME := production_service
APP_IMAGE := local/my-app:latest
MIDDLEWARE_IMAGE := local/python_middleware:latest
ROOT_IMAGE := local/root_base:latest
PORT := 8080
PYTHON_EXEC := python3.12
VENV_DIR := .venv
PIP_EXEC := $(VENV_DIR)/bin/pip3

.PHONY: help setup test clean-venv reload-venv up down reload logs tf-init docker-up docker-down docker-clean clean-install docker-rebuild

help:
	@echo "Usage:"
	@echo ""
	@echo "--- Local Python Development ---"
	@echo "  make setup         : Create Python virtual environment and install all dependencies."
	@echo "  make test          : Run the Python unit tests."
	@echo "  make reload-venv   : Delete and recreate the virtual environment."
	@echo "  make clean-venv    : Remove the virtual environment directory."
	@echo "  Note: After 'make setup', configure your editor to use the ./.venv/bin/python interpreter."
	@echo ""
	@echo "--- Docker & Terraform Workflow ---"
	@echo "  make up          : Start the application using Terraform (Preferred)"
	@echo "  make down        : Destroy infrastructure and clean up images"
	@echo "  make reload      : Rebuild the app image and restart (Terraform)"
	@echo "  make tf-clean    : Remove Terraform state and lock files"
	@echo "  make docker-up   : Build and run using Docker commands (Alternative)"
	@echo "  make docker-down : Stop and remove Docker container"
	@echo "  make docker-rebuild : Force rebuild of Docker images (no cache)"
	@echo ""

# --- Local Python Development ---

# The 'setup' target depends on a sentinel file inside the venv.
# This rule creates the venv and installs dependencies if the sentinel is missing
# or if the requirements files have changed.
$(VENV_DIR)/.setup_complete: src/requirements.txt tests/test-requirements.txt
	@echo "Creating/updating Python virtual environment with $(PYTHON_EXEC)..."
	$(PYTHON_EXEC) -m venv $(VENV_DIR)
	@echo "Installing dependencies..."
	$(PIP_EXEC) install --upgrade pip
	$(PIP_EXEC) install -r src/requirements.txt -r tests/test-requirements.txt
	@echo "Installing Playwright browser dependencies..."
	$(VENV_DIR)/bin/playwright install --with-deps
	@touch $(VENV_DIR)/.setup_complete

setup: $(VENV_DIR)/.setup_complete

test: setup
	@echo "Running unit tests..."
	$(VENV_DIR)/bin/pytest -v

clean-venv:
	@echo "Removing virtual environment..."
	rm -rf $(VENV_DIR)

reload-venv: clean-venv setup

# --- Terraform Workflow (Preferred) ---

tf-init:
	cd $(TF_DIR) && terraform init

up: tf-init
	cd $(TF_DIR) && terraform apply -auto-approve

# Thorough cleanup: Destroy resources and ensure images are removed
down:
	cd $(TF_DIR) && terraform destroy -auto-approve
	@echo "Cleaning up any dangling images..."
	-docker rmi $(APP_IMAGE) $(MIDDLEWARE_IMAGE) $(ROOT_IMAGE) 2>/dev/null || true
	-docker network rm data_platform_network 2>/dev/null || true

# Remove Terraform state, locks, and cached plugins for a fresh start
tf-clean:
	rm -rf $(TF_DIR)/.terraform $(TF_DIR)/.terraform.lock.hcl $(TF_DIR)/terraform.tfstate $(TF_DIR)/terraform.tfstate.backup

# Force rebuild of the application image without destroying network/base images
reload:
	cd $(TF_DIR) && terraform taint docker_image.my_app
	cd $(TF_DIR) && terraform apply -auto-approve

logs:
	-docker logs -f $(APP_NAME) 2>/dev/null || echo "Container $(APP_NAME) not running."

# --- Docker Manual Workflow (Alternative) ---

docker-build:
	docker build -t $(ROOT_IMAGE) -f docker/images/root/Dockerfile .
	docker build -t $(MIDDLEWARE_IMAGE) -f docker/images/middleware/Dockerfile .
	docker build -t $(APP_IMAGE) -f docker/images/app/Dockerfile .

docker-rebuild:
	docker build --no-cache -t $(ROOT_IMAGE) -f docker/images/root/Dockerfile .
	docker build --no-cache -t $(MIDDLEWARE_IMAGE) -f docker/images/middleware/Dockerfile .
	docker build --no-cache -t $(APP_IMAGE) -f docker/images/app/Dockerfile .

docker-run: docker-build
	docker run --rm -d --name $(APP_NAME) \
		-p $(PORT):$(PORT) \
		-e ENVIRONMENT=production \
		-e GOOGLE_APPLICATION_CREDENTIALS=/tmp/keys/application_default_credentials.json \
		-e GOOGLE_CLOUD_PROJECT=aleclabs-website \
		-v $(HOME)/.config/gcloud/application_default_credentials.json:/tmp/keys/application_default_credentials.json:ro \
		$(APP_IMAGE)

docker-up: docker-run

docker-down:
	docker stop $(APP_NAME) || true
	docker rm $(APP_NAME) || true

docker-clean: docker-down
	docker rmi $(APP_IMAGE) $(MIDDLEWARE_IMAGE) $(ROOT_IMAGE) || true