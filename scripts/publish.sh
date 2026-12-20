#!/usr/bin/env bash
set -euo pipefail

# Use only the short-lived workflow token. No cluster credentials on the runner.
repo="https://github.com/$GITHUB_REPOSITORY.git"
image="ghcr.io/${GITHUB_REPOSITORY,,}-checkout"
tag="$image:$GITHUB_SHA"
header=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)
echo "::add-mask::$header"
export GH_AUTH="Authorization: Basic $header"
git_remote() { git --config-env=http.https://github.com/.extraheader=GH_AUTH "$@"; }
current() {
  tip=$(git_remote ls-remote --exit-code "$repo" "refs/heads/$DEFAULT_BRANCH" | cut -f1)
  if [[ "$tip" != "$GITHUB_SHA" ]]; then
    echo "Skipping superseded commit $GITHUB_SHA"
    exit 0
  fi
}
current
printf '%s' "$GH_TOKEN" | docker login ghcr.io --username "$GITHUB_ACTOR" --password-stdin
trap 'docker logout ghcr.io >/dev/null' EXIT
docker tag cloudpilot-checkout:tested "$tag"
docker push "$tag" | tee "$RUNNER_TEMP/push.log"
digest=$(awk '/digest: sha256:/ {print $3}' "$RUNNER_TEMP/push.log" | tail -1)
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "Missing registry digest"; exit 1; }

branch=cloudpilot-deploy
dest="$RUNNER_TEMP/desired"
git init -q -b "$branch" "$dest"
existing=$(git_remote ls-remote "$repo" "refs/heads/$branch")
if [[ -n "$existing" ]]; then
  git_remote -C "$dest" fetch --depth=1 "$repo" "refs/heads/$branch"
  git -C "$dest" merge --ff-only FETCH_HEAD
fi
python3 gitops/render.py "$image@$digest" "$GITHUB_SHA" "$dest/manifests"
python3 -m gitops.policy "$dest/manifests"
git -C "$dest" add -- manifests/checkout.yaml manifests/traffic.yaml
if git -C "$dest" diff --cached --quiet; then
  echo 'Release already recorded'
  exit 0
fi
git -C "$dest" -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
  commit -m "Deploy $GITHUB_SHA at $digest"
current
git_remote -C "$dest" push "$repo" "HEAD:refs/heads/$branch"
printf 'Source `%s`\n\nImage `%s@%s`\n\nManifest commit `%s`\n' \
  "$GITHUB_SHA" "$image" "$digest" "$(git -C "$dest" rev-parse HEAD)" >> "$GITHUB_STEP_SUMMARY"
