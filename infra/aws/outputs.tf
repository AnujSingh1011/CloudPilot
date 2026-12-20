output "cluster_name" {
  value = aws_eks_cluster.main.name
}

output "region" {
  value = var.region
}

output "admin_role_arn" {
  value = aws_eks_access_entry.admin.principal_arn
}

output "vpc_id" {
  value = aws_vpc.main.id
}

output "private_subnet_ids" {
  value = [for subnet in aws_subnet.private : subnet.id]
}

output "ecr_repository_url" {
  value = aws_ecr_repository.checkout.repository_url
}

output "egress_ips" {
  value = [for eip in aws_eip.nat : eip.public_ip]
}
