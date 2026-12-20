# Milestone 8 · Internal developer platform

[Open the portal](http://127.0.0.1:8788/) on the computer running the CloudPilot Kind cluster. This authenticated local console combines self-service deployments, a live checkout overview, cost allocation and recovery reports. The Argo CD checkout is read-only here. Terraform stays in mock mode. The portal has no AWS integration.

## Start locally

Use PowerShell 7.3+, Docker Desktop with Linux containers, kubectl, Kind, Node 24, npm, Python and uv. Prepare the [Kind lab](kubernetes.md) first. Start [monitoring](monitoring.md) and the [OpenCost forward](previews.md) to see metrics and simulated costs. The portal will show unavailable sources if those optional forwards stop.

```powershell
uv sync --locked
# First setup only. Repeating this command resets the owner passphrase.
.\.venv\Scripts\python.exe -m portal.owner
./scripts/start-platform.ps1 -PrepareImages
```

Sign in as `owner`. See [platform security](security.md) for invitations, project policies, approvals and vault access. For the solo walkthrough below, choose project `core`.

The launcher builds checkout v1, v2, the SRE test image and Release Lab, then loads them into the CloudPilot Kind node. Subsequent starts can omit `-PrepareImages` until images change. To run with an existing frontend build and preloaded images, use `.venv/Scripts/python.exe -m portal` from the repository root. Run one portal process and stop it with Ctrl+C.

| Page | What to do |
| --- | --- |
| Overview | Switch between 5, 15 and 30 minutes of checkout traffic. Review the protected checkout's ready replicas, measured quote success and remaining error budget. |
| Environments | Deploy, inspect, update or remove sandboxes. The lock marks the live GitOps checkout. Each row shows its namespace allocation from OpenCost during the last hour using lab prices. A dash means no measurement. |
| Activity | Inspect action status, requested configuration, timestamps and verification details. The last 100 actions are retained. |
| Security | Manage teams, review deployment requests and inspect the vault and audit trail according to your role. |
| Reliability | Start an isolated [recovery drill](reliability.md), inspect its timeline and view recent firing and resolved Alertmanager notifications. |

## Try a release

1. Choose **Deploy service**, select **Checkout API**, enter a unique name such as `payments-qa`, and deploy v1 with two replicas.
2. After verification, open the environment, choose **Connect locally** and then **Open service**. Checkout exposes its FastAPI docs. Release Lab opens the simulator. The connection binds to a random loopback port for up to ten minutes while the portal runs. Use **Stop local access** to close it sooner.
3. Choose **Update**, change to v2 and one replica, and wait for the rollout and service health checks. Changes close any current forward. Choose **Roll back** to restore the previous verified image and replica count.
4. Run a drill and review the new report. The test uses a separate namespace with its own checkout replicas. Its result is independent of the deployment you selected.
5. Choose **Delete** and check the namespace in the confirmation dialog. This removes the entire sandbox and its resources. The portal keeps its activity history.

The Release Lab template runs a single replica because the simulator keeps state in memory. Restarting it loses simulated history. Staging and other portal deployments persist until deleted. They consume local resources. The original simulator at port 8765 remains independent of the portal.

## Operating boundaries

- The portal uses the project-local kubeconfig, context `kind-cloudpilot`, a loopback Kubernetes API and the dedicated Kind node. It has no field for a remote cluster, image URL, command, manifest or load-test target.
- The catalog uses preloaded images, ClusterIP services and the existing workload policy. Each `cloudpilot-dev-*` namespace enforces restricted Pod Security and quota limits. Up to four sandboxes can exist, with one to three checkout replicas each.
- The server tracks namespace and deployment UIDs and guards actions against stale revisions. It checks the namespace UID and resource version at deletion. Keep unrelated resources out of these namespaces. The portal never edits the Argo CD desired-state branch.
- Only one portal operation runs at a time. The server refreshes observations about every ten seconds. A successful update can take a refresh cycle to appear. The [Grafana](http://127.0.0.1:3300/d/cloudpilot-checkout) and OpenCost data sources use local ports 3300 and 19003.
- Receipts and activity live in `.local/platform.json`. Reports live in `.local/reliability`. Keep receipts until sandbox removal. After an interrupted operation, verify cluster state before retrying. A hard process kill may leave a kubectl forward running. Confirm its owner and command before stopping it.
- The server uses the operator's local Kubernetes privileges. Bind only to `127.0.0.1:8788` on a trusted computer. Session checks and project policies guard requests. Privileged local processes can still access the underlying data. A shared deployment needs independent identities and dedicated least-privilege service accounts. No new cluster permissions are granted by this milestone.

## Verification

Run `uv run --frozen pytest -q` and `npm --prefix web run build:platform` after installing dependencies. CI tests request validation, protected targets, namespace ownership, deletion preconditions, rollback receipts, session isolation and metrics parsing. The PR recovery experiment runs on a disposable GitHub-hosted Kind cluster. The portal server itself runs on the operator's machine.
