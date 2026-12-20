# CloudPilot on Kubernetes

> With Milestone 3 enabled, use the [GitOps runbook](gitops.md). Direct image patches and scaling commands below are for the standalone Milestone 2 cluster.

## Use the running system

Open [the live console](http://127.0.0.1:8780) and select **Get quote**. Two notebooks cost ₹250. The response includes the version and pod that calculated the price. [Prometheus](http://127.0.0.1:9095) exposes the underlying time series. The older console on port 8765 remains a standalone simulation.

The traffic deployment sends about ten HTTP requests per second through the checkout ClusterIP. Each request uses a fresh connection. The checkout service validates the product and quantity and returns a quote in integer paise. It stores no customer data and takes no payments.

```mermaid
flowchart LR
  Browser -->|127.0.0.1:8780| Driver[Traffic console and load generator]
  Driver -->|POST /checkout| Service[checkout Service]
  Service --> Pods[Four FastAPI replicas]
  Prometheus -->|Scrape each pod every 2s| Pods
  Argo[Argo Rollouts] -->|Query candidate error rate| Prometheus
  Argo -->|Adjust ReplicaSets| Pods
```

## Start or reconnect

From the repository root in PowerShell on Windows x64, use Docker Desktop in Linux container mode, kubectl and curl. The setup script downloads checksum-verified Kind and Argo Rollouts releases into the ignored .local directory. It creates a single-node cluster and installs a cluster-wide Argo controller exclusively in that cluster. No AWS credentials are needed.

```powershell
docker desktop start
.\scripts\start-live.ps1
.\scripts\connect-live.ps1
```

For an existing healthy cluster with closed port forwards, run only the last command. The scripts use the workspace kubeconfig. Keep it private. The cluster uses local image tags. When changing image contents, use new tags and update the manifest so Kubernetes rolls out new pods.

```powershell
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
kubectl --context kind-cloudpilot -n cloudpilot get pods,rollouts,analysisruns
.\.venv\Scripts\python.exe scripts/check-live.py
```

The check requires a healthy stable rollout, four ready replicas, four Prometheus targets, a correct quote and a clean traffic window with at least 100 requests. Allow a full minute after a failure drill.

## Test a release

The initial deployment starts directly on v2. For a healthy upgrade demonstration, change the image to v1 using the patch below with the tag changed to v1. Wait until both analyses succeed and then reapply the v2 manifest. Both healthy builds implement the same pricing contract.

For the **controlled failure drill** use this exact patch from PowerShell 7. It sends some local traffic to an image that returns HTTP 503 on every fourth valid quote.

```powershell
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
kubectl --context kind-cloudpilot -n cloudpilot patch rollout checkout --type=json -p '[{"op":"replace","path":"/spec/template/spec/containers/0/image","value":"cloudpilot-checkout:faulty"}]'
kubectl --context kind-cloudpilot -n cloudpilot wait --for=jsonpath='{.status.phase}'=Degraded rollout/checkout --timeout=120s
kubectl --context kind-cloudpilot -n cloudpilot get analysisruns,rs
```

Argo uses [replica-based canaries](https://argo-rollouts.readthedocs.io/en/stable/features/canary/). One of four replicas, then two of four, are candidates. Actual request shares vary. After a 24-second pause at each stage, the [analysis](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/) checks the candidate hash only. It rejects a 503 ratio over 5% or fewer than eight estimated requests over 15 seconds. Missing samples also fail the check. The client view includes connection failures that the application counters cannot see.

After a failed analysis, confirm the faulty ReplicaSet scales down to zero and the stable set returns to four. This can take several seconds after the Degraded status appears. Then reconcile the desired image to clear the aborted status.

```powershell
kubectl --context kind-cloudpilot -n cloudpilot apply -f deploy/live/checkout.yaml
kubectl --context kind-cloudpilot -n cloudpilot wait --for=jsonpath='{.status.phase}'=Healthy rollout/checkout --timeout=120s
```

## Test results from 16 December 2026

| Check | Observed result |
| --- | --- |
| Healthy promotion | Both gates passed with 0% application errors on revision f6454df79. Both passed again on revision 844c645fc after adding a five-second drain period. |
| Faulty canary | AnalysisRun checkout-5b4c847d74-4-2 failed with 25.58% candidate errors. The driver recorded 20 HTTP 503 responses out of 80 candidate quotes over its longer window. |
| Automatic rollback | Faulty replicas reached zero and stable replicas returned to four before the desired image was reconciled. |
| Pod replacement | Removed checkout-844c645fc-5xbns. Kubernetes created checkout-844c645fc-x2sr6. Four pods were ready after 6.4 seconds. |
| Recovery | The replacement returned ₹250 for two notebooks. The client saw 585 requests and zero errors in a 60-second recovery window. |

There were intermittent two-second client timeouts during rollout changes, including one after the drain change. The clean recovery window does not establish uninterrupted availability. A future improvement is to evaluate client-side failures alongside server metrics.

## Stop the demo

The traffic generator runs even when the browser is closed. To pause it, run the first command below. To resume, set replicas back to 1 and run the connection script again.

```powershell
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
kubectl --context kind-cloudpilot -n cloudpilot scale deployment/traffic --replicas=0
```

To remove the entire disposable CloudPilot cluster and its ephemeral metrics, run the following from the repository root. The local source and Docker images remain.

```powershell
$env:DOCKER_CONTEXT = 'desktop-linux'
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
.\.local\kind.exe delete cluster --name cloudpilot
```
