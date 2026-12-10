variable "render_api_key" {
  type      = string
  sensitive = true
}
variable "render_owner_id" { type = string }
variable "repo_url" { type = string }
variable "branch" {
  type    = string
  default = "main"
}
variable "region" {
  type    = string
  default = "oregon"
}
variable "web_plan" {
  type    = string
  default = "starter"
}
variable "worker_plan" {
  type    = string
  default = "starter"
}
variable "redis_plan" {
  type    = string
  default = "starter"
}
variable "postgres_plan" {
  type    = string
  default = "basic_256mb"
}
variable "kafka_bootstrap" { type = string }
variable "kafka_sasl_username" {
  type      = string
  sensitive = true
}
variable "kafka_sasl_password" {
  type      = string
  sensitive = true
}
variable "anthropic_api_key" {
  type      = string
  sensitive = true
  default   = ""
}
