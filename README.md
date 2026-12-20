# CloudPilot

[![CloudPilot CI and GitOps](https://github.com/AnujSingh1011/CloudPilot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/AnujSingh1011/CloudPilot/actions/workflows/ci.yml)

CloudPilot demonstrates a canary release from a Git commit to four Kubernetes replicas. Argo Rollouts evaluates the candidate against Prometheus measurements from real requests to a FastAPI checkout service. The cluster runs on Docker Desktop with Kind and needs no AWS account.

## Platform security

[Milestone 9](docs/security.md) adds team-scoped roles, approval queues, replica limits, an encrypted local vault and an audit log. The portal requires sign-in. After installing the locked dependencies, run `.\.venv\Scripts\python.exe -m portal.owner` from a private PowerShell terminal in the project root to set your owner passphrase. Open [CloudPilot](http://127.0.0.1:8788/) and sign in as `owner`. Only the local operator can initialize this account.

## Internal developer platform

[Milestone 8](docs/platform.md) brings live checkout health, environment management, simulated OpenCost allocation, rollback, activity and incident reports into one React and FastAPI console. With the Kind lab running, use `./scripts/start-platform.ps1 -PrepareImages` to prepare the catalog and [open the portal](http://127.0.0.1:8788/). The portal manages its own local sandboxes and keeps the GitOps checkout read-only.

## Follow a release

1. [GitHub Actions](https://github.com/AnujSingh1011/CloudPilot/actions/workflows/ci.yml) tests both services, builds their Docker images, exercises the running containers and scans the checkout image with Trivy.
2. On a successful default branch build, the release job pushes the tested checkout image to GHCR and pins its digest in the [deployment manifests](https://github.com/AnujSingh1011/CloudPilot/tree/cloudpilot-deploy/manifests).
3. A connected Argo CD instance reconciles those manifests. Argo Rollouts uses Prometheus to decide whether to promote or roll back the canary.

Start with the [Kubernetes lab](docs/kubernetes.md) and [GitOps runbook](docs/gitops.md) for setup, registry access, rollback drills and cleanup. With the local port forwards running, open the [traffic console](http://127.0.0.1:8780) to request a quote or [Prometheus](http://127.0.0.1:9095) to explore metrics.

## SRE and chaos engineering

[Milestone 7](docs/reliability.md) tracks a 99.5% quote success objective, remaining error budget and burn rate in Grafana. Run `./scripts/reliability.ps1` to measure Kubernetes recovery under k6 traffic in an isolated local namespace. Each pull request also produces a recovery report.

## DevSecOps and monitoring

[Milestone 6](docs/monitoring.md) adds source and dependency scanning, a checkout SBOM, deployment policies, and a local Prometheus, Grafana and Alertmanager stack. Use the [incident drill](docs/monitoring.md#get-a-live-view) to verify alert delivery and recovery without interrupting checkout.

## Pull request previews and cost allocation

[Milestone 5](docs/previews.md) builds a checkout preview from a reviewed PR commit inside the local Kind cluster. It includes a per-PR namespace, resource quotas, a time limit, a cleanup watcher and an OpenCost report with simulated prices. GitHub Actions also runs a disposable preview for each PR. No AWS account is needed.

## AWS infrastructure

[Terraform configuration](infra/aws) defines a two-zone VPC, private EKS workers, IAM access and an ECR repository. [AWS infrastructure checks](.github/workflows/terraform.yml) run with a mock provider and no AWS credentials. See the [AWS runbook](docs/aws.md) for the cost model, state storage, access, validation and teardown. The existing Kind deployment continues to use GHCR until you deliberately migrate a workload.

## Milestone 1 simulator

The original React and FastAPI lab below remains available for practicing releases without Kubernetes. Its controls affect only the simulator.

### Try the simulation

Open [CloudPilot](http://127.0.0.1:8765) while the server is running.

1. Select **New release → Healthy release → Start canary**. Watch the candidate receive 10%, 50%, then 100% of traffic. After roughly 18 seconds the candidate becomes stable.
2. Select **New release → Faulty release → Start canary**. The first stage passes. At 50% traffic, roughly one in four candidate requests fails. After roughly 12 seconds the controller rolls back.
3. Check **Releases**. The first candidate should still be stable. Compare the final traffic stage, error rate, and elapsed time of each release.
4. Optionally start another release and select **Abort release** to restore the stable version manually.

Each stage requires six simulated seconds and at least 50 candidate requests. More than 5% failures in the current stage triggers rollback. The error denominator is candidate requests only. The graph includes a minute of synthetic baseline traffic when the app starts.

### Run the simulator from source

Use Node.js 24, npm and uv. Run the following from the repository root in PowerShell. The two environment variables keep uv's cache and managed Python inside this workspace.

```powershell
$env:UV_CACHE_DIR = "$PWD\.uv-cache"
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"
uv sync --locked --python 3.13
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m uvicorn cloudpilot.main:app --host 127.0.0.1 --port 8765 --no-access-log
```

For subsequent starts only the last command is needed. Stop the foreground server with Ctrl+C. To stop a background instance, use the following command to identify the owning process and verify its command line before stopping it.

```powershell
$owner = (Get-NetTCPConnection -LocalPort 8765 -State Listen).OwningProcess
Get-CimInstance Win32_Process -Filter "ProcessId = $owner" | Select-Object ProcessId, CommandLine
# Only for the confirmed CloudPilot process
Stop-Process -Id $owner
```

Run a single worker. The release state, latest 50 completed releases, and metrics are in memory. Restarting clears them. This unauthenticated lab is intended for local use only.

### Verify the simulator

```powershell
.\.venv\Scripts\python.exe -m pytest -q
# With a private lab running on port 8765, create and verify two releases
.\.venv\Scripts\python.exe tests/smoke.py
```

[API docs](http://127.0.0.1:8765/docs) describe the release endpoints. The [health check](http://127.0.0.1:8765/healthz) checks the simulation clock. [Prometheus metrics](http://127.0.0.1:8765/metrics) count simulated traffic and outcomes since startup, excluding the chart's initial baseline. No external Prometheus server is required for the dashboard.

### Run the simulator in Docker

With a running Linux container engine, build the image. Bind to a different local port if the source demo is already running.

```powershell
docker build -t cloudpilot:local .
docker run --rm --read-only -p 127.0.0.1:8766:8765 cloudpilot:local
```

Open [the containerized lab](http://127.0.0.1:8766). The container runs as user 10001. The GitHub Actions workflow builds the image and runs the smoke test when this repository is pushed to GitHub.

## Roadmap

| Milestone | Implementation | Evidence of success |
| --- | --- | --- |
| 1. Release lab | React, FastAPI, simulation, tests | A healthy candidate is promoted and a faulty one rolls back |
| 2. Real workloads | Deployed checkout on Kind with Argo Rollouts, Prometheus and a load generator | Measure real HTTP failures, capture a failed analysis, verify stable traffic recovery and pod replacement |
| 3. GitOps | GitHub Actions, GHCR, digest-pinned manifests and Argo CD | Match a source commit to its registry digest, deployment commit and rollout result |
| 4. AWS | Terraform for VPC, EKS, IAM and ECR with offline tests and a cost review | Validate the stack with Terraform's mock AWS provider |
| 5. Cost and previews | Local Kind PR namespaces, quotas, expiry and OpenCost allocation | Verify a quote, inspect cost and confirm namespace removal |
| 6. DevSecOps and monitoring | Trivy, CycloneDX, deployment policies, Grafana and Alertmanager | Reject unsafe manifests, query live checkout metrics and verify firing and resolved notifications |
| 7. SRE and chaos | Error budgets, multi-window alerts, k6 and automated pod replacement | Measure correct quotes, p95 and recovery under load, then verify cleanup |
| 8. Internal developer platform | Self-service catalog, sandbox lifecycle, temporary service access and SRE reports | Deploy, resize, roll back and connect to a sandbox, then verify recovery from the dashboard |
| 9. Platform security | Team roles, protected projects, authorization policies, encrypted secrets and auditing | Block unauthorized actions and require independent review before deploying to a protected project |

