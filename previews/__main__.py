"""Run from the repository root with python -m previews --help."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import yaml

from .model import REPOSITORY, allocation, check_pr, cleanup_reason, estimate, manifest, namespace, owned

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
RECORDS = LOCAL / "previews"
KUBECTL = ["kubectl", "--kubeconfig", str(LOCAL / "kubeconfig"), "--context", "kind-cloudpilot"]
COST_URL = "http://127.0.0.1:19003/allocation/compute"


def utc():
    return datetime.now(timezone.utc).replace(microsecond=0)


def command(args, data=None, timeout=60):
    return subprocess.run(args, input=data, stdout=subprocess.PIPE, check=True, cwd=ROOT,
                          timeout=timeout, env={**os.environ, "DOCKER_CONTEXT": "desktop-linux"}).stdout


def kube(*args, body=None, timeout=60):
    return command([*KUBECTL, *args], json.dumps(body).encode() if body else None, timeout).decode().strip()


def local_only():
    url = kube("config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}")
    if not re.fullmatch(r"https://127\.0\.0\.1:[0-9]+", url):
        raise ValueError("Refusing a non-local Kubernetes API")
    node = kube("get", "nodes", "-o", "jsonpath={.items[*].metadata.name}")
    if node != "cloudpilot-control-plane":
        raise ValueError("Expected only the dedicated CloudPilot Kind node")


def github_state(pr, sha=None):
    namespace(pr)
    url = f"https://api.github.com/repos/{REPOSITORY}/pulls/{pr}"
    with urlopen(Request(url, headers={"User-Agent": "CloudPilot-preview"}), timeout=10) as r:
        return check_pr(json.load(r), pr, sha)


def build(sha):
    # Scope the build to committed inputs, excluding credentials, local state and dirty files.
    if command(["git", "rev-parse", "--verify", sha + "^{commit}"]).decode().strip() != sha:
        raise ValueError("Fetch the reviewed PR commit before building")
    tar = command(["git", "archive", "--format=tar", sha, "checkout", "Dockerfile.checkout",
                   "Dockerfile.checkout.dockerignore", "uv.lock", "pyproject.toml"])
    image = f"cloudpilot-preview:{sha}"
    command(["docker", "build", "--provenance=false", "-t", image, "-f", "Dockerfile.checkout",
             "--build-arg", "RELEASE=" + sha, "-"], tar, timeout=360)
    command([str(LOCAL / "kind.exe"), "load", "docker-image", image, "--name", "cloudpilot"],
            timeout=120)


def record_path(pr):
    return RECORDS / (namespace(pr) + ".json")


def read_record(pr):
    record = json.loads(record_path(pr).read_text())
    if (record["pr"] != pr or not re.fullmatch("[0-9a-f-]{36}", record["uid"])
            or not re.fullmatch("[0-9a-f]{40}", record["sha"])):
        raise ValueError("Invalid preview receipt")
    return record


def metadata(pr):
    raw = kube("get", "namespace", namespace(pr), "--ignore-not-found", "-o", "json")
    return json.loads(raw)["metadata"] if raw else None


def require_owner(meta, record):
    if not meta or not owned(meta, record):
        raise ValueError(f"Missing or mismatched preview ownership for PR {record['pr']}")


def up(pr, sha, minutes):
    if not 1 <= minutes <= 1440:
        raise ValueError("Preview lifetime must be 1 to 1440 minutes")
    github_state(pr, sha)
    if record_path(pr).exists() or metadata(pr):
        raise ValueError("Preview already exists. Verify and remove it before replacing it.")
    build(sha)
    github_state(pr, sha)
    now = utc()
    expires = (now + timedelta(minutes=minutes)).isoformat()
    ns, objects = manifest(pr, sha, expires)
    RECORDS.mkdir(parents=True, exist_ok=True)
    created = json.loads(kube("create", "-f", "-", "-o", "json", body=ns))["metadata"]
    record = {"pr": pr, "sha": sha, "uid": created["uid"], "created": now.isoformat(),
              "expires": expires, "ttl_minutes": minutes}
    require_owner(created, record)
    with record_path(pr).open("x") as out:
        json.dump(record, out)
    # Keep the receipt even on failed setup so expiry can reclaim partial previews.
    for obj in objects:
        kube("create", "-n", namespace(pr), "-f", "-", body=obj)
    kube("-n", namespace(pr), "rollout", "status", "deployment/checkout", "--timeout=90s", timeout=100)
    require_owner(metadata(pr), record)
    health = json.loads(kube("get", "--raw", f"/api/v1/namespaces/{namespace(pr)}/services/checkout:80/proxy/healthz"))
    if health["version"] != sha:
        raise ValueError("Unexpected checkout revision")
    print(json.dumps({**record, "namespace": namespace(pr), "pod": health["pod"]}, indent=2))


def report(pr):
    record = read_record(pr)
    require_owner(metadata(pr), record)
    config = (ROOT / "deploy/cost/opencost.yaml").read_text(encoding="utf-8")
    rates = next(json.loads(doc["data"]["default.json"]) for doc in yaml.safe_load_all(config)
                 if doc["kind"] == "ConfigMap")
    name = namespace(pr)
    result = {"namespace": name, "sha": record["sha"], "expires": record["expires"],
              **estimate(record["ttl_minutes"], rates), "opencost_usd": None}
    start = max(datetime.fromisoformat(record["created"]), utc() - timedelta(hours=2))
    result["window_start"] = start.isoformat()
    url = f"{COST_URL}?window={int(start.timestamp())},{int(utc().timestamp())}&aggregate=namespace&resolution=15s&accumulate=true"
    try:
        with urlopen(url, timeout=15) as r:
            result["opencost_usd"] = allocation(json.load(r), name)
        result["meter"] = "warming up" if result["opencost_usd"] is None else "local allocation"
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        result["meter"] = f"unavailable ({type(exc).__name__})"
    print(json.dumps(result, indent=2))


def remove(record, reason):
    pr = record["pr"]
    name = namespace(pr)
    meta = metadata(pr)
    if meta:
        require_owner(meta, record)
        # The API must still see the exact object checked above at deletion time.
        if not meta.get("deletionTimestamp"):
            kube("delete", "--raw", "/api/v1/namespaces/" + name, "-f", "-",
                 body={"apiVersion": "v1", "kind": "DeleteOptions",
                       "preconditions": {"uid": record["uid"], "resourceVersion": meta["resourceVersion"]}})
        for _ in range(40):
            if metadata(pr) is None:
                break
            time.sleep(1)
        else:
            raise TimeoutError(f"{name} still exists, retaining receipt")
    # Keep an audit record outside the active set.
    record_path(pr).rename(RECORDS / f"removed-{record['uid']}.json")
    print(f"{name} absent, reason={reason}", flush=True)


def sweep(execute=False):
    failed = False
    for path in sorted(RECORDS.glob("cloudpilot-pr-*.json")):
        try:
            pr = int(path.stem.removeprefix("cloudpilot-pr-"))
            record = read_record(pr)
            reason = cleanup_reason(record, utc(), github_state)
            if reason and execute:
                remove(record, reason)
            else:
                print(f"{namespace(pr)}: {reason or 'active'}", flush=True)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(f"Retaining {path.name}: {error}", file=sys.stderr, flush=True)
            failed = True
    return failed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    for action in ("up", "cost", "down"):
        p = sub.add_parser(action)
        p.add_argument("pr", type=int)
        if action == "up":
            p.add_argument("--sha", required=True, help="Full reviewed commit on the personal PR")
            p.add_argument("--minutes", type=int, default=120)
    sub.add_parser("sweep").add_argument("--execute", action="store_true")
    sub.add_parser("watch", help="Sweep every two minutes until no receipts remain")
    args = cli.parse_args()
    local_only()
    if args.action == "up":
        up(args.pr, args.sha, args.minutes)
    elif args.action == "cost":
        report(args.pr)
    elif args.action == "down":
        remove(read_record(args.pr), "manual")
    elif args.action == "sweep":
        return int(sweep(args.execute))
    else:
        while any(RECORDS.glob("cloudpilot-pr-*.json")):
            local_only()
            sweep(True)
            if any(RECORDS.glob("cloudpilot-pr-*.json")):
                time.sleep(120)
    return 0


if __name__ == "__main__":
    sys.exit(main())
