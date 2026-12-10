# ShipGate on Render, as code.
#
# Validation status, stated plainly: `terraform fmt -check` passes. `terraform
# validate` needs the render-oss/render provider from registry.terraform.io,
# which the build environment could not reach, so the resource schemas below
# have NOT been checked by Terraform. Run `terraform init && terraform validate`
# before the first `plan`.
#
# Render has no managed Kafka. The decider and gateway take a Kafka bootstrap
# address and SASL credentials from variables (e.g. a managed Kafka elsewhere).

terraform {
  required_version = ">= 1.6"
  required_providers {
    render = {
      source  = "render-oss/render"
      version = "~> 1.7"
    }
  }
}

provider "render" {
  api_key  = var.render_api_key
  owner_id = var.render_owner_id
}

locals {
  common_env = {
    KAFKA_BOOTSTRAP    = { value = var.kafka_bootstrap }
    KAFKA_SASL_USER    = { value = var.kafka_sasl_username }
    KAFKA_SASL_PASS    = { value = var.kafka_sasl_password }
    SHIPGATE_REDIS_URL = { value = render_redis.features.connection_info.internal_connection_string }
  }
}

# Online feature store and idempotency keys. noeviction: an evicted idempotency
# key would let a redelivered action be decided twice.
resource "render_redis" "features" {
  name              = "shipgate-features"
  plan              = var.redis_plan
  region            = var.region
  max_memory_policy = "noeviction"
}

resource "render_postgres" "vectors" {
  name          = "shipgate-vectors"
  plan          = var.postgres_plan
  region        = var.region
  version       = "16"
  database_name = "shipgate"
  database_user = "shipgate"
}

resource "render_web_service" "api" {
  name              = "shipgate-api"
  plan              = var.web_plan
  region            = var.region
  start_command     = "uvicorn shipgate.api:app --host 0.0.0.0 --port $PORT"
  health_check_path = "/api/health"

  runtime_source = {
    native_runtime = {
      runtime       = "python"
      repo_url      = var.repo_url
      branch        = var.branch
      build_command = "pip install -r requirements.txt"
      auto_deploy   = true
    }
  }

  env_vars = {
    PYTHON_VERSION    = { value = "3.13.4" }
    SHIPGATE_LOG      = { value = "/tmp/attestation.jsonl" }
    ANTHROPIC_API_KEY = { value = var.anthropic_api_key }
  }
}

resource "render_background_worker" "decider" {
  name          = "shipgate-decider"
  plan          = var.worker_plan
  region        = var.region
  start_command = "python -m shipgate.online.service"

  runtime_source = {
    native_runtime = {
      runtime       = "python"
      repo_url      = var.repo_url
      branch        = var.branch
      build_command = "pip install -r requirements.txt"
      auto_deploy   = true
    }
  }

  env_vars = merge(local.common_env, { PYTHON_VERSION = { value = "3.13.4" } })
}

resource "render_web_service" "gateway" {
  name              = "shipgate-gateway"
  plan              = var.web_plan
  region            = var.region
  health_check_path = "/actuator/health"

  runtime_source = {
    docker = {
      repo_url        = var.repo_url
      branch          = var.branch
      context         = "gateway"
      dockerfile_path = "gateway/Dockerfile"
      auto_deploy     = true
    }
  }

  env_vars = local.common_env
}
