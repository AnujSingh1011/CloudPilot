"""Render the GitOps branch from the tested Kubernetes resources."""

import argparse
import re
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[1] / "deploy" / "live"
DIGEST = r"@sha256:[a-f0-9]{64}"
ECR = r"[0-9]{12}\.dkr\.ecr\.[a-z]{2}-[a-z]+-\d+\.amazonaws\.com/cloudpilot-[a-z][a-z0-9-]{0,15}/checkout"
GHCR = r"ghcr\.io/[a-z0-9_.-]+/[a-z0-9_.-]+-checkout"
LOCAL = r"docker\.io/library/cloudpilot-checkout"


def render(image, source, directory):
    local = re.fullmatch(LOCAL + DIGEST, image)
    ghcr = re.fullmatch(GHCR + DIGEST, image)
    if not local and not ghcr and not re.fullmatch(ECR + DIGEST, image):
        raise ValueError("Expected a CloudPilot image pinned by digest")
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        raise ValueError("Expected a full source commit")
    directory.mkdir(parents=True, exist_ok=True)
    for name, kind in (("checkout", "Rollout"), ("traffic", "Deployment")):
        docs = list(yaml.safe_load_all((BASE / f"{name}.yaml").read_text(encoding="utf-8")))
        obj, = [doc for doc in docs if doc["kind"] == kind]
        pod = obj["spec"]["template"]["spec"]
        container, = pod["containers"]
        container["image"] = image
        container["imagePullPolicy"] = "Never" if local else "IfNotPresent"
        # EKS nodes use their IAM role to pull from private ECR.
        if ghcr:
            pod["imagePullSecrets"] = [{"name": "ghcr-cloudpilot"}]
        obj["metadata"]["annotations"] = {"cloudpilot.dev/source": source}
        if kind == "Deployment":
            obj["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] = "-1"
        (directory / f"{name}.yaml").write_text(
            yaml.safe_dump_all(docs, sort_keys=False), encoding="utf-8"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("source")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    render(args.image, args.source, args.directory)
