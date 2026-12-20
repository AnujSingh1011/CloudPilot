variable "aws_account_id" {
  description = "Account permitted to receive this stack. Terraform checks the authenticated account."
  type        = string
  nullable    = false
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id)) && var.aws_account_id != "000000000000"
    error_message = "Provide the intended 12-digit AWS account ID."
  }
}

variable "admin_role_arn" {
  description = "Existing IAM role for the EKS administrator. Use a role you can assume, not an STS session ARN."
  type        = string
  nullable    = false
  validation {
    condition     = can(regex("^arn:aws:iam::${var.aws_account_id}:role/[A-Za-z0-9+=,.@_/-]+$", var.admin_role_arn))
    error_message = "Use a role ARN in the selected AWS account."
  }
}

variable "region" {
  type        = string
  default     = "ap-south-1"
  nullable    = false
  description = "AWS commercial region. Choose two corresponding standard availability zones."
}

variable "availability_zones" {
  type        = list(string)
  default     = ["ap-south-1a", "ap-south-1b"]
  nullable    = false
  description = "Exactly two distinct standard availability zones in region."
  validation {
    condition = length(distinct(var.availability_zones)) == 2 && length(var.availability_zones) == 2 && alltrue([
      for zone in var.availability_zones : can(regex("^${var.region}[a-z]$", zone))
    ])
    error_message = "Select two different zones in the configured region."
  }
}

variable "environment" {
  type        = string
  default     = "dev"
  nullable    = false
  description = "Short environment name for resource names and tags."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,15}$", var.environment))
    error_message = "Use 1 to 16 lowercase letters, digits or hyphens, beginning with a letter."
  }
}

variable "vpc_cidr" {
  type        = string
  default     = "10.42.0.0/16"
  nullable    = false
  description = "Dedicated private /16. Avoid overlap with connected networks and the EKS service range."
  validation {
    condition     = can(cidrnetmask(var.vpc_cidr)) && can(regex("^10[.][0-9]{1,3}[.]0[.]0/16$", var.vpc_cidr))
    error_message = "Choose a network boundary of the form 10.x.0.0/16."
  }
}

variable "operator_cidr" {
  type        = string
  default     = null
  description = "Optional trusted workstation IPv4 /32. Omit for a private-only Kubernetes API."
  validation {
    condition     = var.operator_cidr == null ? true : (can(cidrnetmask(var.operator_cidr)) && endswith(var.operator_cidr, "/32") && var.operator_cidr != "0.0.0.0/32")
    error_message = "The optional public API requires a single operator IPv4 /32."
  }
}

variable "nat_per_az" {
  type        = bool
  default     = false
  nullable    = false
  description = "Use one NAT gateway per zone for independent egress. The shared dev gateway costs less."
}
