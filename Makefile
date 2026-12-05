.DEFAULT_GOAL := help

-include .env

PROJECT_ID ?= $(shell gcloud config get-value project 2>/dev/null)
REGION ?= asia-southeast1
SERVICE_NAME ?= freshkeep-grocery-app
REPO_NAME ?= freshkeep
IMAGE_TAG ?= latest
PORT ?= 8080
MEMORY ?= 1Gi
CPU ?= 1
MIN_INSTANCES ?= 0
MAX_INSTANCES ?= 3
IMAGE_URI = $(REGION)-docker.pkg.dev/$(PROJECT_ID)/$(REPO_NAME)/$(SERVICE_NAME):$(IMAGE_TAG)

# Build optional comma-separated --set-env-vars list for Cloud Run
SPACE := $(empty) $(empty)
COMMA := ,
GCP_ENV_LIST := $(strip $(if $(GEMINI_API_KEY),GEMINI_API_KEY=$(GEMINI_API_KEY)) $(if $(DATABASE_URL),DATABASE_URL=$(DATABASE_URL)))
GCP_ENV_FLAG := $(if $(GCP_ENV_LIST),--set-env-vars "$(subst $(SPACE),$(COMMA),$(GCP_ENV_LIST))")

.PHONY: help test docker-build docker-run docker-down \
	check-project gcp-setup gcp-build gcp-deploy deploy \
	gcp-url gcp-logs gcp-destroy

help: ## Show available make targets and configuration defaults
	@echo "FreshKeep Makefile Targets:"
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""
	@echo "Configurable variables (override via CLI or .env):"
	@echo "  PROJECT_ID=$(PROJECT_ID)"
	@echo "  REGION=$(REGION)  SERVICE_NAME=$(SERVICE_NAME)  REPO_NAME=$(REPO_NAME)"
	@echo "  IMAGE_TAG=$(IMAGE_TAG)  PORT=$(PORT)  MEMORY=$(MEMORY)  CPU=$(CPU)"
	@echo "  MIN_INSTANCES=$(MIN_INSTANCES)  MAX_INSTANCES=$(MAX_INSTANCES)"

test: ## Run backend pytest suite and frontend production build
	backend/.venv/bin/python -m pytest -v backend/tests/test_api.py
	npm --prefix frontend run build

docker-build: ## Build the local Docker image
	docker build -t $(SERVICE_NAME):$(IMAGE_TAG) .

docker-run: ## Build and start the app locally via Docker Compose
	docker compose up --build

docker-down: ## Stop the local Docker Compose stack
	docker compose down

check-project:
	@if [ -z "$(PROJECT_ID)" ] || [ "$(PROJECT_ID)" = "(unset)" ]; then \
		echo "Error: PROJECT_ID is not set." >&2; \
		echo "Pass PROJECT_ID=<your-gcp-project-id>, set it in .env, or run: gcloud config set project <your-gcp-project-id>" >&2; \
		exit 1; \
	fi

gcp-setup: check-project ## Enable required GCP APIs and create Artifact Registry repo
	gcloud services enable \
		run.googleapis.com \
		artifactregistry.googleapis.com \
		cloudbuild.googleapis.com \
		--project $(PROJECT_ID)
	@if gcloud artifacts repositories describe $(REPO_NAME) \
		--location $(REGION) \
		--project $(PROJECT_ID) >/dev/null 2>&1; then \
		echo "Artifact Registry repository '$(REPO_NAME)' already exists in $(REGION)."; \
	else \
		gcloud artifacts repositories create $(REPO_NAME) \
			--repository-format=docker \
			--location $(REGION) \
			--project $(PROJECT_ID) \
			--description="FreshKeep container images"; \
	fi

gcp-build: check-project ## Build and push container image to Artifact Registry via Cloud Build
	gcloud builds submit --tag $(IMAGE_URI) --project $(PROJECT_ID) .

gcp-deploy: check-project ## Deploy container image to Google Cloud Run
	gcloud run deploy $(SERVICE_NAME) \
		--image $(IMAGE_URI) \
		--project $(PROJECT_ID) \
		--region $(REGION) \
		--platform managed \
		--allow-unauthenticated \
		--port $(PORT) \
		--memory $(MEMORY) \
		--cpu $(CPU) \
		--min-instances $(MIN_INSTANCES) \
		--max-instances $(MAX_INSTANCES) \
		$(GCP_ENV_FLAG)

deploy: gcp-build gcp-deploy ## Build and deploy FreshKeep to Google Cloud Run

gcp-url: check-project ## Print the deployed Cloud Run HTTPS URL
	@gcloud run services describe $(SERVICE_NAME) \
		--region $(REGION) \
		--project $(PROJECT_ID) \
		--format='value(status.url)'

gcp-logs: check-project ## Read recent logs from the deployed Cloud Run service
	gcloud run services logs read $(SERVICE_NAME) \
		--region $(REGION) \
		--project $(PROJECT_ID) \
		--limit=50

gcp-destroy: check-project ## Delete the deployed Cloud Run service
	gcloud run services delete $(SERVICE_NAME) \
		--region $(REGION) \
		--project $(PROJECT_ID)
