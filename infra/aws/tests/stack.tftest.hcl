# Terraform mocks all AWS APIs, including during the in-memory apply.
mock_provider "aws" {
  mock_data "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/CloudPilotAdmin" }
  }
  mock_resource "aws_launch_template" {
    defaults = { id = "lt-0123456789abcdef0", latest_version = 1 }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/oidc.eks.ap-south-1.amazonaws.com/id/TEST" }
  }
  override_resource {
    target = aws_iam_role.cluster
    values = { arn = "arn:aws:iam::123456789012:role/cloudpilot-dev-cluster" }
  }
  override_resource {
    target = aws_iam_role.nodes
    values = { arn = "arn:aws:iam::123456789012:role/cloudpilot-dev-nodes" }
  }
  override_resource {
    target = aws_iam_role.cni
    values = { arn = "arn:aws:iam::123456789012:role/cloudpilot-dev-cni" }
  }
  mock_resource "aws_eks_cluster" {
    defaults = {
      identity = [{ oidc = [{ issuer = "https://oidc.eks.ap-south-1.amazonaws.com/id/TEST" }] }]
    }
  }
}

variables {
  aws_account_id = "123456789012"
  admin_role_arn = "arn:aws:iam::123456789012:role/CloudPilotAdmin"
}

run "private_development_stack" {
  command = apply

  assert {
    condition = length(aws_subnet.private) == 2 && length(aws_subnet.public) == 2 && alltrue([
      for s in aws_subnet.private : !s.map_public_ip_on_launch
    ]) && toset([for s in aws_subnet.private : s.cidr_block]) == toset(["10.42.16.0/20", "10.42.32.0/20"])
    error_message = "Use two private /20 networks distinct from the public subnets."
  }
  assert {
    condition = length(aws_nat_gateway.egress) == 1 && alltrue([
      for k, route in aws_route.egress : route.nat_gateway_id == aws_nat_gateway.egress["0"].id &&
      aws_route_table_association.private[k].route_table_id == route.route_table_id &&
      aws_route_table_association.private[k].subnet_id == aws_subnet.private[k].id
    ]) && toset(aws_vpc_endpoint.s3.route_table_ids) == toset([for t in aws_route_table.private : t.id])
    error_message = "Dev must route through the shared NAT with a regional S3 gateway."
  }
  assert {
    condition     = aws_eks_cluster.main.vpc_config[0].endpoint_private_access && !aws_eks_cluster.main.vpc_config[0].endpoint_public_access && toset(aws_eks_node_group.workers.subnet_ids) == toset(output.private_subnet_ids) && toset(aws_eks_cluster.main.vpc_config[0].subnet_ids) == toset(output.private_subnet_ids)
    error_message = "Both control plane network interfaces and workers belong on private subnets."
  }
  assert {
    condition     = !aws_eks_cluster.main.access_config[0].bootstrap_cluster_creator_admin_permissions && aws_eks_access_policy_association.admin.principal_arn == var.admin_role_arn && aws_eks_cluster.main.upgrade_policy[0].support_type == "STANDARD"
    error_message = "Use the designated admin instead of creator privileges and opt out of extended support."
  }
  assert {
    condition     = length(aws_iam_role_policy_attachment.nodes) == 2 && aws_eks_addon.cni.service_account_role_arn == aws_iam_role.cni.arn && jsondecode(aws_iam_role.cni.assume_role_policy).Statement[0].Condition.StringEquals["oidc.eks.ap-south-1.amazonaws.com/id/TEST:sub"] == "system:serviceaccount:kube-system:aws-node"
    error_message = "Only the aws-node service account should receive the VPC CNI role."
  }
  assert {
    condition     = aws_launch_template.nodes.metadata_options[0].http_tokens == "required" && aws_launch_template.nodes.metadata_options[0].http_put_response_hop_limit == 1 && tobool(one(aws_launch_template.nodes.block_device_mappings).ebs[0].encrypted) && aws_eks_node_group.workers.scaling_config[0].desired_size == 2
    error_message = "Use two workers with encrypted storage and IMDSv2."
  }
  assert {
    condition     = aws_ecr_repository.checkout.image_tag_mutability == "IMMUTABLE" && !aws_ecr_repository.checkout.force_delete && aws_ecr_repository.checkout.image_scanning_configuration[0].scan_on_push && one(jsondecode(aws_ecr_lifecycle_policy.checkout.policy).rules).selection.tagStatus == "untagged"
    error_message = "Keep tagged releases, block forced deletion and scan pushed images."
  }
}

run "per_zone_nat_and_restricted_operator" {
  command = apply
  variables {
    nat_per_az    = true
    operator_cidr = "203.0.113.8/32"
  }

  assert {
    condition = length(aws_nat_gateway.egress) == 2 && alltrue([
      for k, route in aws_route.egress : route.nat_gateway_id == aws_nat_gateway.egress[k].id &&
      aws_nat_gateway.egress[k].subnet_id == aws_subnet.public[k].id &&
      aws_subnet.public[k].availability_zone == aws_subnet.private[k].availability_zone
    ])
    error_message = "Each private route must use the NAT in its own zone."
  }
  assert {
    condition     = aws_eks_cluster.main.vpc_config[0].endpoint_private_access && aws_eks_cluster.main.vpc_config[0].endpoint_public_access && one(aws_eks_cluster.main.vpc_config[0].public_access_cidrs) == var.operator_cidr
    error_message = "Preserve private access and open only the specified /32."
  }
}

run "reject_world_access" {
  command = plan
  variables { operator_cidr = "0.0.0.0/0" }
  expect_failures = [var.operator_cidr]
}

run "reject_cross_account_admin" {
  command = plan
  variables { admin_role_arn = "arn:aws:iam::111111111111:role/Other" }
  expect_failures = [var.admin_role_arn]
}

run "reject_mismatched_role_path" {
  command = plan
  variables { admin_role_arn = "arn:aws:iam::123456789012:role/other/path/CloudPilotAdmin" }
  expect_failures = [data.aws_iam_role.admin]
}

run "reject_duplicate_zones" {
  command = plan
  variables { availability_zones = ["ap-south-1a", "ap-south-1a"] }
  expect_failures = [var.availability_zones]
}

run "reject_public_network" {
  command = plan
  variables { vpc_cidr = "8.8.0.0/16" }
  expect_failures = [var.vpc_cidr]
}
