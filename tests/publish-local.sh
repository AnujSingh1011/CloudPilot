#!/usr/bin/env bash
# Exercise the real branch publishing code without registry or GitHub credentials.
set -euo pipefail
export GIT_ALLOW_PROTOCOL=file GIT_TERMINAL_PROMPT=0
export GITHUB_REPOSITORY=Example/CloudPilot DEFAULT_BRANCH=main GH_TOKEN=fixture GITHUB_ACTOR=fixture
work=$(mktemp -d)
export GITHUB_STEP_SUMMARY="$work/summary"
export remote="$work/origin.git"
git init -q --bare -b main "$remote"
git init -q -b main "$work/src"
git -C "$work/src" config user.name Fixture
git -C "$work/src" config user.email fixture@localhost
git() {
  local args=() item
  for item in "$@"; do
    if [[ "$item" == "https://github.com/$GITHUB_REPOSITORY.git" ]]; then
      item="$remote"
    fi
    args+=("$item")
  done
  command git "${args[@]}"
}
docker() {
  case "$1" in
    login) cat >/dev/null ;;
    push) echo "fixture: digest: sha256:$(printf '%064d' 1) size: 321" ;;
    tag|logout) return 0 ;;
    *) exit 1 ;;
  esac
}
python3() { python "$@"; }
export -f git docker python3
init_checkout=$(python -c 'import yaml
with open("gitops/local/source.yaml") as f:
    _, deployment = yaml.safe_load_all(f)
init = deployment["spec"]["template"]["spec"]["initContainers"][0]
assert init["command"] == ["sh", "-ec"]
assert init["args"][1:] == ["checkout", "/data/cloudpilot.git", "/source/release.bundle"]
print(init["args"][0])')
for i in 1 2; do
  git -C "$work/src" commit -q --allow-empty -m "Version $i"
  git -C "$work/src" push -q "$remote" main
  export GITHUB_SHA=$(git -C "$work/src" rev-parse HEAD)
  export RUNNER_TEMP="$work/job$i"
  mkdir "$RUNNER_TEMP"
  bash scripts/publish.sh
  git --git-dir="$remote" show cloudpilot-deploy:manifests/checkout.yaml | grep -F "$GITHUB_SHA"
  # Reuse the same volume across restarts and across releases.
  git --git-dir="$remote" bundle create "$work/release-$i.bundle" refs/heads/cloudpilot-deploy
  for attempt in 1 2; do
    sh -ec "$init_checkout" checkout "$work/served.git" "$work/release-$i.bundle"
    test "$(git -C "$work/served.git" rev-parse HEAD)" = "$(git --git-dir="$remote" rev-parse cloudpilot-deploy)"
  done
done
if sh -ec "$init_checkout" checkout "$work/served.git" "$work/missing.bundle" 2>"$work/missing.log"; then
  echo "Missing bundle incorrectly accepted" >&2
  exit 1
fi
test "$(git --git-dir="$remote" rev-list --count cloudpilot-deploy)" = 2
export GITHUB_SHA=$(git -C "$work/src" rev-parse HEAD~1)
export RUNNER_TEMP="$work/old"
bash scripts/publish.sh
test ! -e "$RUNNER_TEMP/push.log"
echo "Verified publication, restart, fast-forward, missing bundle rejection and stale build rejection."
