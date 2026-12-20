"""A single graceful pod loss in a fresh local Kind namespace under bounded load."""

import json
import os
import re
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from .model import (LABEL, P95_MS, RECOVERY_SECONDS, TARGET, evaluate, namespace,
                    ready_pods, replacement, resources, samples, verify_owner)


def cluster(env):
    if env.get("GITHUB_ACTIONS") != "true":
        return "cloudpilot", ".local/kubeconfig"
    run = env["GITHUB_RUN_ID"] + "-" + env["GITHUB_RUN_ATTEMPT"]
    if (env["RUNNER_ENVIRONMENT"] != "github-hosted" or env["GITHUB_EVENT_NAME"] != "pull_request"
            or not re.fullmatch("[0-9]+-[0-9]+", run)):
        raise RuntimeError("Expected the hosted PR preview cluster")
    return "preview-" + run, env["KUBECONFIG"]


def wait(description, condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = condition()
        if result:
            return result
        time.sleep(1)
    raise TimeoutError(description)


def main():
    name, config = cluster(os.environ)
    run = secrets.token_hex(6)
    ns = namespace(run)
    space, objects, load = resources(run)
    report = {"namespace": ns, "started": datetime.now(timezone.utc).isoformat(),
              "objectives": {"success": TARGET, "p95_ms_below": P95_MS,
                             "recovery_seconds": RECOVERY_SECONDS},
              "passed": False, "cleanup": False, "timeline": []}
    folder = Path(".local/reliability")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (ns + ".json")
    start = time.monotonic()

    def event(message):
        report["timeline"].append({"seconds": round(time.monotonic()-start, 2), "event": message})
        print(message, flush=True)

    def kubectl(*args, data=None, scoped=True, timeout=25):
        command = ["kubectl", "--kubeconfig", config, "--context", "kind-" + name]
        if scoped:
            command.extend(["-n", ns])
        result = subprocess.run(command + list(args), capture_output=True, text=True,
                                input=json.dumps(data) if data else None, timeout=timeout)
        if result.returncode:
            raise RuntimeError(f"kubectl {args[0]} failed: {result.stderr.strip()[:500]}")
        return result.stdout.strip()

    def verify():
        meta = json.loads(kubectl("get", "namespace", ns, "-o", "json", scoped=False))["metadata"]
        verify_owner(meta, run, uid)

    def pods():
        data = kubectl("get", "pods", "-l", f"app=checkout,{LABEL}={run}", "-o", "json")
        return ready_pods(json.loads(data)["items"], run)

    def phase():
        return kubectl("get", "pod/load", "-o", "jsonpath={.status.phase}")

    def baseline():
        state = phase()
        if state == "Pending":
            return None
        if state != "Running":
            raise RuntimeError("k6 stopped before injection: " + kubectl("logs", "load", "--tail=4"))
        rows = samples(kubectl("logs", "load"))
        if len(rows) < 150:
            return None
        if (any(not row["ok"] for row in rows) or rows[-1]["at"] > 20000
                or {row["pod"] for row in rows} != set(before)):
            raise RuntimeError("Unhealthy or late baseline, skipping fault")
        return len(rows)

    uid = None
    try:
        url = kubectl("config", "view", "--minify", "-o",
                      "jsonpath={.clusters[0].cluster.server}", scoped=False)
        if not re.fullmatch(r"https://127[.]0[.]0[.]1:[0-9]+", url):
            raise RuntimeError("Expected a loopback Kind API")
        kubectl("get", "node", name + "-control-plane", "-o", "name", scoped=False)
        uid = json.loads(kubectl("create", "-f", "-", "-o", "json",
                                 data=space, scoped=False))["metadata"]["uid"]
        event("Created " + ns)
        for obj in objects:
            kubectl("create", "-f", "-", data=obj)
        kubectl("rollout", "status", "deploy/checkout", "--timeout=90s", timeout=100)
        before = pods()
        if len(before) != 3:
            raise RuntimeError("Expected three ready checkout pods")
        report["before"] = before
        kubectl("create", "-f", "-", data=load)
        report["baseline_requests"] = wait("Waiting for healthy load", baseline, 110)
        verify()
        if pods() != before or phase() != "Running":
            raise RuntimeError("Baseline changed, refusing fault")
        victim = sorted(before)[0]
        report["victim"] = victim
        event("Removing one ready replica under load: " + victim)
        fault = time.monotonic()
        kubectl("delete", "pod", victim, "--wait=false")
        new = wait("Waiting for a new Ready pod", lambda: replacement(before, pods(), victim), 55)
        recovery = time.monotonic() - fault
        report.update(replacement=new, recovery_seconds=round(recovery, 3))
        event(f"Replacement {new} ready after {recovery:.2f}s")
        state = wait("Waiting for k6", lambda: (p if (p := phase()) in ("Failed", "Succeeded")
                                                 else None), 85)
        rows = samples(kubectl("logs", "load"))
        report["after"] = pods()
        if replacement(before, report["after"], victim) != new:
            raise RuntimeError("Replacement or survivors changed during verification")
        report.update(evaluate(rows, new, recovery, state == "Succeeded"))
        event("Completed quote validation and recovery checks")
    except Exception as exc:
        report["failure"] = str(exc)
    finally:
        if uid:
            try:
                verify()
                kubectl("delete", "namespace", ns, "--wait=true", "--timeout=90s",
                        scoped=False, timeout=100)
                report["cleanup"] = not kubectl("get", "namespace", ns, "--ignore-not-found",
                                                "-o", "name", scoped=False)
                event("Checked namespace removal")
            except Exception as exc:
                report["cleanup_failure"] = str(exc)
        report["passed"] = report["passed"] and report["cleanup"]
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(path, json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
