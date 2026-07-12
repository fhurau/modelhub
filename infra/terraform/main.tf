# ModelHub target production architecture (AWS, ap-northeast-1).
#
# This code is written and CI-validated (fmt/validate) as the documented target
# design. It is intentionally NEVER applied by this repository's tooling — the
# project runs locally via docker compose and proves cloud-readiness on a local
# kind cluster. No AWS account or credentials are required anywhere.

terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

module "network" {
  source   = "./modules/network"
  project  = var.project
  vpc_cidr = var.vpc_cidr
}

module "ecr" {
  source  = "./modules/ecr"
  project = var.project
}

module "s3" {
  source      = "./modules/s3"
  project     = var.project
  environment = var.environment
}

module "rds" {
  source            = "./modules/rds"
  project           = var.project
  vpc_id            = module.network.vpc_id
  subnet_ids        = module.network.private_subnet_ids
  app_sg_id         = module.network.app_security_group_id
  instance_class    = var.db_instance_class
  allocated_storage = var.db_allocated_storage
}

module "elasticache" {
  source     = "./modules/elasticache"
  project    = var.project
  vpc_id     = module.network.vpc_id
  subnet_ids = module.network.private_subnet_ids
  app_sg_id  = module.network.app_security_group_id
  node_type  = var.redis_node_type
}

module "alb" {
  source          = "./modules/alb"
  project         = var.project
  vpc_id          = module.network.vpc_id
  subnet_ids      = module.network.public_subnet_ids
  certificate_arn = var.certificate_arn
}

module "ecs" {
  source              = "./modules/ecs"
  project             = var.project
  aws_region          = var.aws_region
  subnet_ids          = module.network.private_subnet_ids
  app_sg_id           = module.network.app_security_group_id
  target_group_arn    = module.alb.target_group_arn
  image               = "${module.ecr.repository_url}:latest"
  desired_count       = var.api_desired_count
  cpu                 = var.api_cpu
  memory              = var.api_memory
  artifact_bucket_arn = module.s3.bucket_arn
  database_url_secret = module.rds.database_url_secret_arn
  redis_url           = "redis://${module.elasticache.endpoint}:6379/0"
}
