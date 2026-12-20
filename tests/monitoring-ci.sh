#!/usr/bin/env bash
set -euo pipefail

kubectl kustomize deploy/monitoring | python -m gitops.policy --monitoring
cd deploy/monitoring

# Test with the exact binaries deployed by Kind.
image() {
  python -c 'import sys, yaml
with open("stack.yaml") as stream:
    containers = yaml.safe_load(stream)["spec"]["template"]["spec"]["containers"]
print(next(c["image"] for c in containers if c["name"] == sys.argv[1]))' "$1"
}
opts=(--rm --network=none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop=ALL -v "$PWD:/config:ro" -w /config)
prometheus=$(image prometheus)
docker run "${opts[@]}" --entrypoint=/bin/promtool "$prometheus" check config prometheus.yml
docker run "${opts[@]}" --entrypoint=/bin/promtool "$prometheus" test rules rules.test.yml
docker run "${opts[@]}" --entrypoint=/bin/amtool "$(image alertmanager)" check-config alertmanager.yml
