"""Render the local preview resources for the single-use GitHub-hosted Kind job."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from .model import estimate, manifest, namespace


def main():
    number = int(os.environ["PREVIEW_NUMBER"])
    sha = os.environ["GITHUB_SHA"]
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()
    ns, objects = manifest(number, sha, expiry)
    out = Path(os.environ["RUNNER_TEMP"])
    (out / "namespace.json").write_text(json.dumps(ns))
    (out / "preview.yaml").write_text(yaml.safe_dump_all(objects))
    costs = yaml.safe_load_all(Path("deploy/cost/opencost.yaml").read_text())
    rates = next(json.loads(d["data"]["default.json"]) for d in costs if d["kind"] == "ConfigMap")
    hourly = estimate(60, rates)["requested_usd_per_hour"]
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(f"### Preview `{namespace(number)}`\n\n")
        summary.write(f"Tested revision `{sha}` in a disposable Kind cluster. "
                      f"Requested resource estimate is ${hourly:.5f}/hour at lab rates. "
                      "No AWS account is used. The runner removes this cluster at job exit.\n")


if __name__ == "__main__":
    main()
