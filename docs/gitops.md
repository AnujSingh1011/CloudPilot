# CloudPilot GitOps runbook

Open the [traffic console](http://127.0.0.1:8780) or [Prometheus](http://127.0.0.1:9095). The console shows client observations. Check promotion and rollback decisions through Argo Rollouts.

## What runs where

The local deployment uses Argo CD v3.6.7 on kind-cloudpilot. Its AppProject allows Services, Deployments, Rollouts and AnalysisTemplates only in the cloudpilot namespace. The local Git service serves an immutable snapshot per deployment inside the cluster. The snapshot contains only the two generated manifest files. The local source repository, kubeconfig, scanner cache and tokens stay outside that snapshot.

The GitHub workflow is ready for a repository with Actions and Packages enabled. Once connected, the release path is as follows.

```mermaid
flowchart LR
  PR[Pull request] --> CI[Tests and Docker smoke checks]
  Push[Default branch] --> CI
  CI --> Scan[Trivy on saved checkout image]
  Scan -->|Default branch only| Publish[Push tested archive to GHCR]
  Publish --> Git[cloudpilot-deploy branch with digest]
  Git --> CD[Argo CD]
  CD --> Rollouts[Argo Rollouts]
  Rollouts -->|Evaluate candidate| Prometheus
```

The simulator image is built and tested separately. The image containing checkout and the traffic generator is the release artifact. Trivy blocks fixable HIGH or CRITICAL findings. The workflow checks the source revision on the downloaded image, pushes a commit-tagged image, and renders manifests with the digest returned by the registry. The release job serializes writes and checks the current default branch tip before publication and before advancing the branch. It uses the [workflow token](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow) for repository and package writes. No Kubernetes credentials go to GitHub.

## Run locally

Use Windows x64, PowerShell 7.4+, Git, Docker Desktop in Linux mode, kubectl, curl and uv. Use the repository root. The first two commands prepare a clean workspace. Existing installations can proceed directly to the GitOps script after committing build inputs.

```powershell
uv sync --locked --python 3.13
.\scripts\start-live.ps1
.\scripts\deploy-gitops.ps1
.\scripts\connect-live.ps1
```

The GitOps script checks for uncommitted build inputs, runs pytest, builds and scans the image, then verifies the digest in Kind. It generates a commit under .local/release and serves it from a read-only in-cluster HTTP endpoint via a Git bundle in a ConfigMap. The ConfigMap size limit makes this a small local lab. Local commits require another deploy-gitops run. Argo CD independently reconciles the published snapshot and corrects drift. The controller can briefly report Suspended while a canary is pausing for analysis.

## Verify the deployment

```powershell
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
kubectl --context kind-cloudpilot -n argocd get application cloudpilot
kubectl --context kind-cloudpilot -n cloudpilot get rollout,analysisrun
kubectl --context kind-cloudpilot -n cloudpilot get rollout checkout -o 'jsonpath={.spec.template.spec.containers[0].image}'
.\.venv\Scripts\python.exe scripts/check-live.py
```

The application should be Synced and Healthy with four ready checkout pods. The client check needs 100 requests and a clean one-minute window. A traffic pod update can close the dashboard port forward. Refresh the dashboard once and run connect-live.ps1 again if it disconnects.

During the local verification, both analysis gates on revision 66fddd6cd9 passed with a zero error ratio. A deliberate annotation change was restored by Argo CD in about 2.2 seconds. The branch publication test used a local bare Git repository and a simulated registry response. A hosted Actions run and an actual GHCR upload remain separate checks.

## Connect a private GitHub repository

1. Push the source to an authorized repository's default branch. The release job needs permission to publish packages and fast-forward the dedicated cloudpilot-deploy branch. Reserve that branch for generated manifests. Protect the default branch with review and CI checks.
2. Verify the first workflow completed. Its summary lists the source commit, package digest and deployment commit. Confirm the package and branch exist before changing the source.
3. Run the following in a private PowerShell session with the actual owner and repository name. The registration script prompts for a read-only GitHub token limited to repository contents and a separate [GHCR classic token with read:packages](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry). It stores [repository credentials](https://argo-cd.readthedocs.io/en/stable/operator-manual/declarative-setup/) and the [image pull secret](https://kubernetes.io/docs/tasks/configure-pod-container/pull-image-private-registry/) in the local cluster. Keep these values out of chat, Git, logs and shell history. Use a trusted local cluster and revoke the tokens when retiring it.

```powershell
.\scripts\register-read-access.ps1 -Repository OWNER/CloudPilot -GitHubUser USERNAME
.\scripts\connect-github.ps1 -Repository OWNER/CloudPilot -Preview
.\scripts\connect-github.ps1 -Repository OWNER/CloudPilot
```

The source switch replaces the local source allowlist with the specified GitHub URL. It waits for a healthy sync and verifies the live image belongs to the expected GHCR repository. A green release job confirms publication. Check Argo CD separately for deployment health.

## Recovery

Argo Rollouts can restore healthy traffic while leaving an unsuccessful update marked Degraded. Revert the offending source commit on the default branch through the normal review process. The next successful release publishes a new manifest commit. For the local snapshot, revert the source and rerun deploy-gitops.ps1. Avoid directly patching managed Kubernetes resources because [Argo CD self-healing](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) will restore the Git version.

For cleanup see [the local cluster guide](kubernetes.md#stop-the-demo). Scaling managed workloads manually is temporary while self-healing is enabled.
