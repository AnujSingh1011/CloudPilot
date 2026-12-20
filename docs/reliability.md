# Milestone 7 · SRE and chaos engineering

**Hypothesis.** With three ready checkout replicas and a steady 20 quotes per second, removing one pod should preserve correct responses and leave the Deployment able to restore its desired capacity within 30 seconds.

The live service has a rolling service-level objective (SLO). A separate, disposable namespace tests recovery against a fixed workload. This separation keeps experiment traffic out of release decisions and the live error budget. Both run locally on Kind. No AWS provider, credentials or cloud resources are involved.

## Measure the live service

Use the [monitoring runbook](monitoring.md) to install the updated bundle and reconnect Grafana. Reapplying changed configuration replaces the monitoring pod and starts a new local history.

```powershell
./scripts/monitoring.ps1 Install
./scripts/monitoring.ps1 Connect
./scripts/monitoring.ps1 Check
```

The [checkout dashboard](http://127.0.0.1:3300/d/cloudpilot-checkout) adds four panels for observed success, remaining budget, burn rate and request count. The lab target is **99.5% valid quote success over 30 minutes**. These are project defaults for a short demonstration.

- The error fraction is total 5xx responses divided by total valid quote requests. Prometheus calculates counter increases per series before combining replicas. Request counts are estimates.
- Remaining budget is `1 - error_fraction / 0.005`. A 0.25% error fraction leaves 50%. Negative values show overspend.
- Burn rate is the five-minute error fraction divided by 0.005. At 4×, the service is failing 2% of requests. The [multi-window alert](https://sre.google/workbook/alerting-on-slos/) also checks the last minute.
- The panels use available samples during the first 30 minutes. Missing or idle data gives no measured success ratio. A reachability failure before a request reaches the application is outside the counter. Consult the scrape and traffic alerts alongside this SLO.

| Signal | Decision |
| --- | --- |
| CheckoutBudgetBurn | Both one- and five-minute burn exceed 4× for 30 seconds, with at least 1 request/s and 300 observed requests. Inspect recent releases, status codes and readiness. |
| CheckoutBudgetExhausted | No budget remains for one minute with 1,000+ observed requests. Pause discretionary changes, compare revisions and follow the [rollback runbook](gitops.md) if the release caused failures. |
| Recovery | Confirm the error rate returns to normal and the rolling budget replenishes. Record the impacted revision, duration and corrective action. |

These alerts inform operators. Existing Argo Rollouts analysis still controls automatic release decisions.

## Run the experiment

Start the [Kind lab](kubernetes.md) and install the locked Python dependencies with `uv sync --locked`. In PowerShell 7.3+ at the repository root, run the following.

```powershell
./scripts/reliability.ps1
Get-ChildItem .local/reliability/*.json | Sort-Object LastWriteTime -Descending |
    Select-Object -First 1 | Get-Content -Raw | ConvertFrom-Json
```

The script builds the checkout image from this working tree and loads it into kind-cloudpilot. The [runner](../reliability/__main__.py) accepts only the project-local loopback cluster or the isolated GitHub-hosted PR cluster. It takes no target URL or namespace argument.

1. Create a randomly named restricted namespace, a three-replica Deployment based on the real checkout pod template and an internal Service. No new RBAC grants are needed.
2. Start a bounded [k6 constant-arrival-rate scenario](https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/) for 60 seconds. Each request uses a fresh connection and verifies SKU, quantity, total, currency and serving pod. The test only requests quotes.
3. Require at least 150 correct responses from all three pods collectively within the first 20 seconds. Confirm the namespace UID, run label, unchanged ready set and active load before injecting a fault.
4. Gracefully delete one experiment pod. The Deployment controller replaces it. Record elapsed time from deletion request to observing a new Ready pod alongside both original survivors. Polling and API overhead count toward the measured time.
5. Require a correct response from that new pod. Recheck all three identities at the end of the load test. Verify namespace ownership again and remove the temporary namespace in cleanup, including on test failure.

| Gate | Required result |
| --- | --- |
| Load | At least 1,200 completed samples, zero dropped iterations |
| Correctness | At least 99.5% correct, allowing six errors at 1,200 requests |
| Latency | HTTP request duration p95 below 250 ms |
| Self-healing | Replacement Ready in at most 30 seconds and serving correct quotes |
| Cleanup | Test namespace confirmed absent |

The JSON report includes a timeline, before and after pod UIDs, checks, request count, error count, remaining allowance and latency. The reported p95 uses nearest rank. k6 also enforces its own thresholds. A failed gate exits nonzero. PR CI uses the tested image after preview cleanup and uploads the report as `checkout-recovery` for 14 days.

### Example local result

One run recorded 1,201 requests, zero incorrect quotes and a 1.358 ms p95. Ready capacity recovered in 5.764 seconds. The replacement handled 324 correct requests. These measurements describe a graceful pod deletion on one machine. They do not establish resilience to node loss, regional failure or sustained production traffic.

### Investigate a failure

- If the baseline fails, check image loading, pod readiness and Docker Desktop resources. The runner skips injection on a bad baseline.
- For missed requests or a latency breach, inspect the report and the k6 exit status. Check connection churn and CPU saturation before changing thresholds.
- For slow replacement, inspect startup time, readiness probes and scheduler events. A different surviving pod identity fails the experiment.
- If interrupted, the k6 pod has a 150-second deadline. A hard process kill can leave the namespace behind. List namespaces with `kubectl --kubeconfig .local/kubeconfig --context kind-cloudpilot get ns -l cloudpilot.dev/experiment`. Match the exact printed name and run label, inspect contents, then remove only that run's namespace. Never target the live checkout namespace.
