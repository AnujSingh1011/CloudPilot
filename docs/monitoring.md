# DevSecOps and incident response

Milestone 6 runs on the existing [Kind checkout lab](kubernetes.md). It needs PowerShell 7.3+, Docker Desktop, kubectl and the project-local Kind kubeconfig. It creates no AWS resources, uses no AWS credentials and leaves Terraform in mock mode.

## Get a live view

From the repository root, with the four checkout replicas and traffic generator running, use the following commands.

```powershell
./scripts/monitoring.ps1 Install
./scripts/monitoring.ps1 Connect
./scripts/monitoring.ps1 Check
./scripts/monitoring.ps1 Drill
```

Open [Checkout health](http://127.0.0.1:3300/d/cloudpilot-checkout). Connect prints the kubectl PID. Reconnect after pod replacement or a Docker restart. Stop the forward with `Stop-Process -Id <printed-PID>` after confirming the process is the monitoring port-forward.

Install applies the Kustomize bundle in [deploy/monitoring](../deploy/monitoring). A change to a generated ConfigMap changes its name and rolls the pod. Check executes every panel query via Grafana and waits for four reporting replicas, positive throughput and at most 5% errors. It also prints current Alertmanager alerts. On a new installation, allow time for at least two scrapes. A missing error ratio means no measured traffic, not a successful request.

The [SRE runbook](reliability.md) describes the four additional SLO panels, budget alerts and a separate pod replacement experiment. The monitoring Drill command tests only the notification path.

## Follow a signal

1. A dedicated Prometheus discovers checkout pod IPs through the headless service every five seconds. It leaves the short-window Argo Rollouts Prometheus and the OpenCost instance alone.
2. Recording rules aggregate successful scrapes, total valid quote rate and the request-weighted 5xx fraction. Four reporting pods indicate scrape health. Compare this to Kubernetes readiness when investigating failures.
3. Grafana reads these series via a [provisioned datasource and dashboard](https://grafana.com/docs/grafana/latest/administration/provisioning/). The timeline includes pending and firing alerts. Filter by revision using the traffic legend.
4. [Alertmanager](https://prometheus.io/docs/alerting/latest/configuration/) groups notifications by cluster, alert name and severity. A loopback webhook logs firing and resolved events. It keeps the last 100 in memory. No paging account, cloud storage or external delivery is configured.

Drill returns HTTP 503 only on a dedicated synthetic scrape target. It verifies a fresh firing event in both Alertmanager and the receiver, restores the target in a cleanup block, then verifies resolution and checkout health. The failure expires after 120 seconds even if the client disconnects. The drill never changes checkout replicas or serves errors to customers.

```powershell
$k = @('--kubeconfig', '.local/kubeconfig', '--context', 'kind-cloudpilot')
kubectl @k -n cloudpilot-monitoring logs deployment/monitoring -c receiver --tail=20
kubectl @k -n cloudpilot-monitoring logs deployment/monitoring -c alertmanager --tail=20
kubectl @k -n cloudpilot get rollout,deploy,pods
kubectl @k -n cloudpilot get endpointslices -l kubernetes.io/service-name=checkout-pods
```

## Respond to alerts

| Alert | Trigger | First response |
| --- | --- | --- |
| CheckoutUnavailable | No successful checkout scrapes for 30s, including missing DNS targets | Check EndpointSlices, pod readiness, DNS and Prometheus logs before declaring a customer outage. |
| CheckoutDegraded | One to three targets for 2m | Inspect pod events, resource pressure and rollout progress. Adjust the threshold if the desired replica count changes. |
| CheckoutHighErrors | 5xx fraction above 5% at 1+ requests/s for 1m | Compare HTTP codes and revisions with the last deployment. Review the [rollback procedure](gitops.md). |
| CheckoutTrafficMissing | Targets up but no traffic or counters for 2m | Check the traffic generator, checkout service and metric names. |
| AlertmanagerUnavailable | Missing or failed Alertmanager scrapes for 30s | Inspect its logs and readiness directly. This failure may block notification delivery. |
| IncidentDeliveryFailed | Webhook request failures in the last 5m | Compare Alertmanager and receiver logs. Re-run Drill after repair. |
| CloudPilotDrill | Synthetic target down for 10s | Expect a resolution after the drill. Check the receiver if it persists. |

## Security gates

- CI checks the rendered monitoring bundle, invokes the same digest-pinned Prometheus and Alertmanager binaries used in Kind, and runs [Prometheus rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/). Run `uv run --frozen bash tests/monitoring-ci.sh` on Linux with Docker and kubectl.
- Trivy scans a Git archive of the current commit for secrets and checks runtime dependencies in the lockfiles and the tested checkout image for fixable HIGH and CRITICAL findings. Matched secret contents stay out of published reports. If a credential is committed, revoke or rotate it immediately. A clean scan cannot guarantee there are no secrets or vulnerabilities.
- Download the 14-day `checkout-sbom` artifact in the Actions run for the [CycloneDX software inventory](https://trivy.dev/latest/docs/supply-chain/sbom/) of the tested checkout image.
- [Policy checks](../gitops/policy.py) run against GitOps output before the deployment commit. Tests also cover local application and preview templates. They reject unsafe privileges, host access, writable roots, missing CPU or memory settings, unexpected resources and mutable release images. The monitoring namespace enforces [Restricted Pod Security](https://kubernetes.io/docs/concepts/security/pod-security-standards/). There are no new Kubernetes RBAC grants or service account tokens.

## Operating limits and cleanup

This lab trades availability for a small footprint. One pod hosts four processes on loopback, without an Ingress or Service. Anyone with access to the local forward can use the anonymous Grafana Viewer. Keep it on a trusted machine. Prometheus retains up to six hours with a 256 MB retention target. Pod replacement loses local data and alert state. The stack cannot report its own total failure. A production deployment needs independent availability checks, persistent replicated storage, authenticated access and an external on-call route.

To remove only this milestone, stop the forward, confirm that the dedicated namespace contains only the lab and run the following with the `$k` arguments above. This also removes older generated ConfigMaps.

```powershell
kubectl @k -n cloudpilot-monitoring get all,configmaps
kubectl @k delete namespace cloudpilot-monitoring
```
