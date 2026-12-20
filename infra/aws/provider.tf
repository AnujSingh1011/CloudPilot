locals {
  name               = "cloudpilot-${var.environment}"
  zones              = { for index, zone in var.availability_zones : tostring(index) => zone }
  nat_zones          = { for index, zone in local.zones : index => zone if var.nat_per_az || index == "0" }
  kubernetes_version = "1.36"
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.aws_account_id]

  default_tags {
    tags = {
      Project     = "CloudPilot"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}
