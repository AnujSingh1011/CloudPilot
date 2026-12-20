# CloudPilot on AWS

[Terraform source](../infra/aws) defines the infrastructure for a separate AWS environment. The existing Kind lab still tracks the GHCR deployment branch. Creating the AWS stack does not move traffic, install Argo CD, or copy application images.

## Architecture

```mermaid
flowchart TB
  IAM[Existing administrator role] --> Access[EKS API access entry]
  Access --> EKS[EKS 1.36 control plane]
  subgraph VPC[CloudPilot VPC]
    subgraph ZoneA[First availability zone]
      A[Private worker subnet A] --> NAT[Public subnet A - NAT gateway]
    end
    subgraph ZoneB[Second availability zone]
      B[Private worker subnet B] -. optional .-> NATB[Public subnet B - second NAT]
    end
    B -->|shared egress by default| NAT
    A --> S3[S3 gateway endpoint]
    B --> S3
    EKS --> A
    EKS --> B
    NAT --> IGW[Internet gateway]
    NATB --> IGW
  end
  Workers[Node IAM role] -->|pull only| ECR[Private ECR checkout repository]
  CNI[aws-node service account] -->|OIDC| Network[Dedicated VPC CNI IAM role]
```

- Two private /20s carry cluster interfaces and workers. Two public /24s host egress. No subnet automatically assigns public IPs. The shared NAT is a single failure domain and cross-zone traffic may cost extra. Set `nat_per_az = true` for independent egress.
- The API defaults to private access. From a workstation outside the VPC use a private network connection or explicitly set `operator_cidr` to your trusted public IPv4 /32. Private access stays enabled. Creator admin permissions are disabled. Use an existing, assumable administrator role in the selected account. The Terraform caller needs permission to look up the role.
- Two on-demand x86 AL2023 workers use encrypted 30 GiB gp3 volumes and require IMDSv2. The managed group spans two zones with a range of two to four workers. The maximum is a limit, not an installed autoscaler.
- EKS manages CoreDNS, kube-proxy and VPC CNI. The [CNI role](https://docs.aws.amazon.com/eks/latest/userguide/cni-iam-role.html) trusts only the cluster's `kube-system/aws-node` service account. Control plane logs expire after 14 days. Review the [EKS version calendar](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html) before deployment. Standard support is selected to avoid extended-support charges and permits AWS to upgrade the cluster when standard support ends.
- ECR encrypts images, scans on push, disallows overwriting tags and expires untagged images after 14 days. A nonempty repository blocks deletion. Use unique release tags and deploy digests.

## Cost review before applying

Approximate USD for 730 hours in Mumbai (`ap-south-1`) using December 2026 list prices, before credits or taxes. Check the [AWS calculator](https://calculator.aws/) before approving a plan.

| Resource | Estimate | USD |
| --- | --- | ---: |
| [Standard EKS control plane](https://aws.amazon.com/eks/pricing/) | 730 h × $0.10 | 73.00 |
| [Linux t3.medium](https://aws.amazon.com/ec2/pricing/on-demand/) | 2 × 730 h × $0.0448 | 65.41 |
| [gp3 storage](https://aws.amazon.com/ebs/pricing/) | 60 GB × $0.0912 | 5.47 |
| [Zonal NAT gateway](https://aws.amazon.com/vpc/pricing/) | 730 h × $0.056 | 40.88 |
| [Public IPv4](https://aws.amazon.com/vpc/pricing/) | 730 h × $0.005 | 3.65 |
| **Default fixed subtotal** | | **188.41** |

The two-NAT option raises this to **$232.94**. Regional rates come from the [AWS Mumbai price list CSV](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/ap-south-1/index.csv) for Linux on-demand shared tenancy, gp3, and zonal NAT. Add $0.056 per GB processed through NAT, data transfer, CPU credits, CloudWatch, ECR and any state bucket charges. An extra node, a load balancer or other workloads change this estimate. Stopping Docker Desktop has no effect on AWS billing.

## Test without AWS credentials

Use Terraform 1.17.3 from the repository root. On this Windows checkout the verified executable is under `.local/terraform-1.17.3`. Other machines can use Terraform on PATH. The [CI workflow](../.github/workflows/terraform.yml) has read-only repository access and no AWS credentials.

```powershell
terraform -chdir=infra/aws fmt -check -recursive
terraform -chdir=infra/aws init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

Terraform tests use [a mock AWS provider](https://developer.hashicorp.com/terraform/language/tests/mocking). They exercise the resource graph and teardown in memory. They cannot establish IAM permissions, regional capacity, service quotas, pricing or successful live provisioning.

## Review a real plan

1. Choose a sandbox account. Confirm budget alerts, EKS availability, NAT and Elastic IP quotas and the two zones. Check for network overlap with the VPC and the Kubernetes service range `172.20.0.0/16`.
2. Authenticate locally with an AWS CLI profile, preferably via IAM Identity Center. Keep credentials out of Git, GitHub Actions and Terraform variables. Check that the administrator role exists and is assumable before creating the cluster.
3. Copy `infra/aws/terraform.tfvars.example` to `infra/aws/terraform.tfvars`. Replace the deliberately invalid account placeholder and the role ARN. Select an unused environment name per account. Terraform limits the provider to that account and verifies the role path.
4. Use a separate state per environment. For shared use, prepare a private versioned S3 bucket with public access blocked, restricted IAM access and encryption. Copy `backend.tf.example` to `backend.tf` and set the bucket, region and unique state key before the first real initialization. The [S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3) uses native lock files. For existing state, review `terraform init -migrate-state` before switching. Without the optional backend, the state is local. Protect and back it up until teardown.

```powershell
$env:AWS_PROFILE = "your-sandbox-profile"
aws sts get-caller-identity
terraform -chdir=infra/aws init -lockfile=readonly
terraform -chdir=infra/aws plan -out=review.tfplan
terraform -chdir=infra/aws show review.tfplan
```

Confirm the target account, administrator, CIDRs, node count, cost and deletion impact. Keep saved plans private. Only after approval, apply the reviewed plan. This starts billable AWS resources.

```powershell
terraform -chdir=infra/aws apply review.tfplan
terraform -chdir=infra/aws output
```

## Verify AWS without changing the Kind context

Use a separate kubeconfig and a network path to the EKS endpoint. If already signed in as the designated admin role, omit `--role-arn` to avoid re-assuming the same role.

```powershell
$region = terraform -chdir=infra/aws output -raw region
$cluster = terraform -chdir=infra/aws output -raw cluster_name
$role = terraform -chdir=infra/aws output -raw admin_role_arn
New-Item -ItemType Directory -Force .local | Out-Null
$kube = "$PWD/.local/$cluster.kubeconfig"
aws eks update-kubeconfig --region $region --name $cluster --role-arn $role --kubeconfig $kube --alias $cluster
kubectl --kubeconfig $kube --context $cluster get nodes -o wide
kubectl --kubeconfig $kube --context $cluster -n kube-system get pods
aws ecr describe-repositories --region $region --repository-names "$cluster/checkout"
```

Expect two Ready workers with private addresses, healthy CoreDNS, kube-proxy and aws-node pods, and an immutable repository. EKS workload deployment is a separate operation. Install Argo Rollouts, Prometheus, Argo CD and the namespace with EKS-specific access first. Use a separate GitOps target for AWS so the Kind lab remains independent.

After promoting a tested image into ECR under its source commit tag, render a candidate using the registry digest. The renderer skips GHCR secrets for ECR. This command writes only to `.local`.

```powershell
$repo = terraform -chdir=infra/aws output -raw ecr_repository_url
$source = git rev-parse HEAD
$digest = aws ecr describe-images --region $region --repository-name "$cluster/checkout" --image-ids "imageTag=$source" --query 'imageDetails[0].imageDigest' --output text
.\.venv\Scripts\python.exe gitops/render.py "$repo@$digest" $source .local/aws-manifests
```

## Teardown and billing checks

Remove workload-created load balancers, persistent volumes and related resources while controllers still run. If the ECR repository contains images, review and preserve required releases before explicitly emptying it. Never enable forced deletion as a shortcut. Save the VPC ID, cluster name and egress addresses from Terraform outputs before destroying.

```powershell
terraform -chdir=infra/aws plan -destroy -out=destroy.tfplan
terraform -chdir=infra/aws show destroy.tfplan
# Run only after reviewing and approving the exact deletions.
terraform -chdir=infra/aws apply destroy.tfplan
terraform -chdir=infra/aws state list
```

Check the AWS console in the selected account and region for remaining EKS clusters, node groups, EC2 instances, EBS volumes, NAT gateways, Elastic IPs, load balancers, ECR images and log groups. Review Cost Explorer after billing data arrives. Empty Terraform state alone cannot prove zero residual charges. Any separate state bucket and its historical versions remain outside this stack.
