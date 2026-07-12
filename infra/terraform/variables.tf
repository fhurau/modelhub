variable "project" {
  description = "Project name used as a resource prefix"
  type        = string
  default     = "modelhub"
}

variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "ap-northeast-1"
}

variable "environment" {
  description = "Deployment environment (staging/prod)"
  type        = string
  default     = "staging"
}

variable "vpc_cidr" {
  description = "VPC CIDR block"
  type        = string
  default     = "10.0.0.0/16"
}

variable "db_instance_class" {
  description = "RDS instance class"
  type        = string
  default     = "db.t4g.micro"
}

variable "db_allocated_storage" {
  description = "RDS storage (GiB)"
  type        = number
  default     = 20
}

variable "redis_node_type" {
  description = "ElastiCache node type"
  type        = string
  default     = "cache.t4g.micro"
}

variable "certificate_arn" {
  description = "ACM certificate ARN for HTTPS on the ALB (empty = HTTP only, e.g. pre-DNS)"
  type        = string
  default     = ""
}

variable "api_desired_count" {
  description = "Number of API tasks"
  type        = number
  default     = 2
}

variable "api_cpu" {
  description = "Fargate task CPU units"
  type        = number
  default     = 512
}

variable "api_memory" {
  description = "Fargate task memory (MiB)"
  type        = number
  default     = 1024
}
