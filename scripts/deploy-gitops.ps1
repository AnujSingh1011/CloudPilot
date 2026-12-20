# Run on Windows x64 in PowerShell 7 with a healthy Milestone 2 cluster.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')
$env:DOCKER_CONTEXT = 'desktop-linux'
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
$env:PATH = "$PWD\.local;$env:PATH"
if (!(Test-Path $env:KUBECONFIG)) { throw 'Run start-live.ps1 first.' }
if (!(Test-Path .local/kind.exe)) { throw 'Missing workspace Kind binary.' }
if (git status --porcelain -- checkout Dockerfile.checkout Dockerfile.checkout.dockerignore deploy/live gitops pyproject.toml uv.lock) {
    throw 'Commit build and manifest changes before deploying.'
}
$commit = git rev-parse HEAD
$script:cluster = @('--context','kind-cloudpilot')
kubectl @cluster -n cloudpilot get deploy prometheus
if (!(Test-Path .local/argocd-install.yaml)) {
    curl.exe -fLsS --retry 2 https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.7/manifests/install.yaml -o .local/argocd-install.yaml
}
$file='.local/argocd-install.yaml'
if ((Get-FileHash $file).Hash -ne 'D66136C93D0BB5AF563E5DC784DFDF1276E13A2E2DBCD559454C84EBEBCFBB04') {throw 'Argo CD checksum mismatch'}
if (!(kubectl --context kind-cloudpilot get namespace argocd --ignore-not-found -o name)) {kubectl --context kind-cloudpilot create namespace argocd}
kubectl --context kind-cloudpilot -n argocd apply --server-side -f $file
if ($LASTEXITCODE) {throw 'Argo CD install failed'}
$existing = kubectl @cluster -n argocd get application cloudpilot --ignore-not-found -o jsonpath='{.spec.source.repoURL}'
if ($existing -and $existing -ne 'http://manifest-git.cloudpilot.svc.cluster.local/cgi-bin/git/cloudpilot.git') {
    throw 'Argo CD already tracks an external repository. Refusing to replace it.'
}

if (!(Test-Path .local/trivy/trivy.exe)) {
    curl.exe -fLsS --retry 2 https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_windows-64bit.zip -o .local/trivy.zip
    if ((Get-FileHash .local/trivy.zip).Hash -ne 'a9edb7f1fa8cc1617368dc9012a949448f37e0649f3995028bf15d0915115ceb') { throw 'Trivy checksum mismatch' }
    Expand-Archive .local/trivy.zip .local/trivy -Force
}
.\.venv\Scripts\python.exe -m pytest -q
docker build --quiet --provenance=false -t cloudpilot-checkout:gitops --build-arg RELEASE=gitops -f Dockerfile.checkout .
docker image save -o .local/checkout.tar cloudpilot-checkout:gitops
.\.local\trivy\trivy.exe image --cache-dir .local/trivy-db --input .local/checkout.tar --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --no-progress --exit-code 1 --format json --output .local/trivy-report.json
if ($LASTEXITCODE) { throw 'Image failed Trivy gate' }
kind load docker-image cloudpilot-checkout:gitops --name cloudpilot
$digest = docker image inspect cloudpilot-checkout:gitops --format '{{.Id}}'
$image = "docker.io/library/cloudpilot-checkout@$digest"
if ($digest -notmatch '^sha256:[a-f0-9]{64}$') {throw "Image not found"}
$ctrLine = docker exec cloudpilot-control-plane ctr -n k8s.io images ls | Select-String 'cloudpilot-checkout:gitops '
if ("$ctrLine" -notmatch $digest) {throw 'Kind image digest mismatch'}
docker exec cloudpilot-control-plane ctr -n k8s.io images tag --force docker.io/library/cloudpilot-checkout:gitops $image
if ($LASTEXITCODE) {throw 'Could not register image digest'}
docker build --quiet --provenance=false -t cloudpilot-git:local gitops/local; if ($LASTEXITCODE){exit 1}; kind load docker-image cloudpilot-git:local --name cloudpilot

# Only share the generated deployment tree with the isolated Git endpoint.
$repo = '.local/release'
if (!(Test-Path "$repo/.git")) { git init -b cloudpilot-deploy $repo }
.\.venv\Scripts\python.exe gitops/render.py $image $commit "$repo/manifests"
git -C $repo add -- manifests/checkout.yaml manifests/traffic.yaml
if (git -C $repo diff --cached --name-only) {
    git -C $repo -c user.name=CloudPilot -c user.email=cloudpilot@localhost commit -m "Deploy $commit at $image"
}
$release = git -C $repo rev-parse HEAD
git -C $repo bundle create ../release.bundle refs/heads/cloudpilot-deploy
kubectl @cluster -n cloudpilot create configmap cloudpilot-release --from-file=release.bundle=.local/release.bundle --dry-run=client -o yaml |
    kubectl @cluster -n cloudpilot apply --server-side -f -
kubectl @cluster -n cloudpilot apply -f gitops/local/source.yaml
kubectl @cluster -n cloudpilot patch deployment manifest-git --type=merge -p ('{"spec":{"template":{"metadata":{"annotations":{"cloudpilot.dev/release":"' + $release + '"}}}}}')
kubectl @cluster -n cloudpilot rollout status deploy/manifest-git --timeout=90s
kubectl @cluster -n argocd apply -f gitops/application.yaml
kubectl @cluster -n argocd annotate application cloudpilot argocd.argoproj.io/refresh=hard --overwrite
Write-Host "Expected revision $release"
kubectl @cluster -n argocd wait application/cloudpilot "--for=jsonpath={.status.sync.revision}=$release" --timeout=120s
kubectl @cluster -n argocd wait application/cloudpilot --for=jsonpath='{.status.sync.status}'=Synced --timeout=150s
kubectl @cluster -n argocd wait application/cloudpilot --for=jsonpath='{.status.health.status}'=Healthy --timeout=240s
kubectl @cluster -n cloudpilot wait rollout/checkout --for=jsonpath='{.status.phase}'=Healthy --timeout=180s
kubectl @cluster -n argocd get application cloudpilot
