# PR previews and OpenCost

This lab runs on Docker and Kind. It does not call AWS APIs or create AWS resources. The Terraform suite remains on its [mock AWS provider](../infra/aws/tests/stack.tftest.hcl).

## Two ways to test a change

| Location | What runs | Lifetime |
| --- | --- | --- |
| GitHub-hosted pull request check | The job loads the scanned checkout image into a [temporary Kind cluster](https://kind.sigs.k8s.io/docs/user/quick-start/), checks its revision and a quote, and prints the estimate in the job summary. | Deletes the namespace and verifies absence. A shell trap removes the cluster when the step exits. |
| Windows workstation | A reviewed PR head runs as one private checkout service on `kind-cloudpilot`. OpenCost allocates cost by namespace. | The local watcher removes the namespace on PR closure or expiry, whichever it detects first. |

Each `cloudpilot-pr-N` namespace uses restricted Pod Security, a LimitRange and a ResourceQuota. It allows one Deployment, up to two pods, one ClusterIP Service, 200m CPU and 256 MiB of requested memory in total. LoadBalancer Services, NodePorts and persistent volume claims are capped at zero. The container runs without a service account token and has a read-only root filesystem. Other pods can still reach the Service over the cluster network. Use only trusted code.

## Local prerequisites

Use the [existing Kind lab](kubernetes.md), PowerShell 7, Docker Desktop, Git, kubectl and the project virtual environment. Work from the repository root. The CLI uses the ignored `.local/kubeconfig`, checks the loopback API and requires the single `cloudpilot-control-plane` node. GitHub state comes from the public AnujSingh1011/CloudPilot API without a token. No GitHub job receives a workstation kubeconfig.

OpenCost is optional. Without it, the cost command still reports the requested-resource estimate. Review [the manifest](../deploy/cost/opencost.yaml) before installing. It creates a persistent cluster-wide reader for workload and node metadata, including pod specifications, plus ConfigMap list/watch permission in `cloudpilot-cost` only. There are no permissions for Secrets, node proxy, or writes. The read-only watcher uses mounted pricing defaults. Optional lookups of individual configuration maps may log access warnings.

```powershell
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
kubectl --context kind-cloudpilot apply -f deploy/cost/opencost.yaml
kubectl --context kind-cloudpilot -n cloudpilot-cost rollout status deployment/opencost
kubectl --context kind-cloudpilot -n cloudpilot-cost port-forward deployment/opencost 19003:9003 --address 127.0.0.1
```

Keep the port forward running in its own terminal while using the cost command. Reconnect if the pod restarts. Skip installation when the collector is already healthy.

## Run a reviewed PR

Use an open, owner-authored PR from this repository. Forks are rejected. Replace 1 with the PR number. Review the fetched commit before building. The build takes only checkout sources, Docker inputs and dependency files from that commit. Local edits are excluded.

```powershell
$pr = 1
git fetch origin "refs/pull/$pr/head"
$sha = git rev-parse FETCH_HEAD
git show --stat $sha
.\.venv\Scripts\python.exe -m previews up $pr --sha $sha --minutes 120
.\.venv\Scripts\python.exe -m previews watch
```

**Keep the watcher running.** It polls every two minutes until no active receipts remain. The allowed TTL is 1 to 1440 minutes. A powered-off machine or stopped watcher delays cleanup. Restart the watcher after resuming. No permanent scheduled task is installed. Use a second terminal for status and manual control.

```powershell
$pr = 1
.\.venv\Scripts\python.exe -m previews cost $pr
.\.venv\Scripts\python.exe -m previews sweep
kubectl --kubeconfig .local/kubeconfig --context kind-cloudpilot -n "cloudpilot-pr-$pr" port-forward service/checkout 18781:80 --address 127.0.0.1
```

While the preview port forward runs, open [its health endpoint](http://127.0.0.1:18781/healthz) or post a quote from another terminal.

```powershell
Invoke-RestMethod http://127.0.0.1:18781/checkout -Method Post -ContentType application/json -Body '{"sku":"notebook","quantity":2}'
```

## Interpret the estimate

The [local price model](https://opencost.io/docs/configuration/on-prem/) uses simulated USD rates. A 50m CPU and 64 MiB memory request costs `0.05 × 0.030 + 0.0625 × 0.004 = $0.00175/hour`. A two-hour preview estimates $0.00350. This excludes node idle time, control plane, storage and network costs. It is not an AWS bill.

The [OpenCost allocation API](https://opencost.io/docs/integrations/api/) uses the preview namespace and the most recent two hours at most, starting no earlier than this preview's creation. The dedicated local Prometheus instance collects OpenCost metrics including resource requests. It does not scrape kubelet usage or use cloud billing data. Its local history resets on restart. Allow a few minutes for samples. Missing or invalid samples remain unavailable. The full-lifetime estimate and the partial observed window will differ.

## Cleanup and recovery

- `python -m previews sweep` previews cleanup decisions. Add `--execute` to remove expired or confirmed closed previews once. A GitHub failure leaves unexpired previews alone. Expiration works without GitHub.
- `python -m previews down 1` removes only the recorded PR 1 namespace. Use this before rebuilding at a different SHA. Image cache entries remain available locally.
- Receipts live in `.local/previews`. The CLI checks ownership labels, source, expiry and UID, and submits UID and resource-version preconditions with the deletion. It archives the receipt only after absence is confirmed. Never remove the receipt while a preview is active. A missing receipt or changed ownership requires inspection.
- To retire monitoring, check that `cloudpilot-cost` contains only these lab resources, stop its port forward and run `kubectl --kubeconfig .local/kubeconfig --context kind-cloudpilot delete -f deploy/cost/opencost.yaml`. This also removes the dedicated namespace, local metric history and cluster reader.

## Verification on Kind

PR #1 at `a889ab8` was deployed for five minutes. A two-notebook quote returned INR 250.00. A server-side dry run rejected an extra Service. OpenCost reported $0.00012 shortly before expiry against a $0.00014583 full-lifetime estimate. The watcher confirmed the namespace was gone. The established checkout rollout remained healthy with four replicas. A separate regression test simulates PR closure without closing a real PR.
