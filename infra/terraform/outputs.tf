output "alb_dns_name" {
  description = "Public entrypoint of the API"
  value       = module.alb.dns_name
}

output "ecr_repository_url" {
  description = "Where deploy pipelines would push images"
  value       = module.ecr.repository_url
}

output "artifact_bucket" {
  description = "S3 bucket holding model artifacts"
  value       = module.s3.bucket_name
}

output "rds_endpoint" {
  description = "PostgreSQL endpoint"
  value       = module.rds.endpoint
}

output "redis_endpoint" {
  description = "ElastiCache endpoint"
  value       = module.elasticache.endpoint
}
