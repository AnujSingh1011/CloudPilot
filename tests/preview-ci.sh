#!/usr/bin/env bash
set -euo pipefail

# This test may run only on an isolated GitHub-hosted Linux runner.
[[ "$GITHUB_EVENT_NAME" == pull_request && "$RUNNER_ENVIRONMENT" == github-hosted ]]
[[ "$PREVIEW_NUMBER" =~ ^[1-9][0-9]{0,8}$ && "$GITHUB_SHA" =~ ^[a-f0-9]{40}$ ]]
export KUBECONFIG="$RUNNER_TEMP/preview-kubeconfig"
cluster="preview-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
ns="cloudpilot-pr-$PREVIEW_NUMBER"
kind="$RUNNER_TEMP/kind"
curl --fail --location --silent --show-error --retry 3 \
  https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64 -o "$kind"
echo "aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d  $kind" | sha256sum -c -
chmod +x "$kind"
uv run --frozen python -m previews.ci
trap '"$kind" delete cluster --name "$cluster"' EXIT
"$kind" create cluster --name "$cluster" --wait 120s
image="cloudpilot-preview:$GITHUB_SHA"
docker tag cloudpilot-checkout:tested "$image"
"$kind" load docker-image "$image" --name "$cluster"
kubectl create -f "$RUNNER_TEMP/namespace.json"
kubectl -n "$ns" create -f "$RUNNER_TEMP/preview.yaml"
kubectl -n "$ns" rollout status deploy/checkout --timeout=90s
kubectl -n "$ns" get resourcequota
kubectl -n "$ns" port-forward service/checkout 18781:80 --address 127.0.0.1 &
forward=$!
curl -fsS --max-time 3 --retry 10 --retry-all-errors --retry-delay 1 \
  http://127.0.0.1:18781/healthz
curl -fsS --json '{"sku":"notebook","quantity":2}' http://127.0.0.1:18781/checkout |
  python -c 'import json,os,sys; q=json.load(sys.stdin); assert q["version"]==os.environ["GITHUB_SHA"] and q["total_paise"]==25000; print(q)'
kill "$forward"
kubectl delete namespace "$ns" --wait --timeout=90s
test -z "$(kubectl get namespace "$ns" --ignore-not-found -o name)"
echo "Verified checkout and removed the disposable preview namespace."

# Reuse the isolated runner cluster and the very same scanned checkout build.
docker tag cloudpilot-checkout:tested cloudpilot-sre:local
"$kind" load docker-image cloudpilot-sre:local --name "$cluster"
uv run --frozen python -m reliability
