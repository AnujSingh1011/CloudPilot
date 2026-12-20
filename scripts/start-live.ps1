# Run from PowerShell on Windows x64 with Docker Desktop in Linux mode.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$env:DOCKER_CONTEXT = 'desktop-linux'
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
$env:PATH = "$PWD\.local;$env:PATH"
[void][IO.Directory]::CreateDirectory("$PWD\.local")

function Get-VerifiedFile($Url, $Path, $Hash) {
    if (!(Test-Path -LiteralPath $Path)) {
        curl.exe -fsSL --retry 2 $Url -o $Path
        if ($LASTEXITCODE) { throw "Download failed for $Url" }
    }
    if ((Get-FileHash -LiteralPath $Path).Hash -ne $Hash) {
        throw "Checksum mismatch for $Path"
    }
}

function Invoke-CloudPilotKubectl {
    kubectl --context kind-cloudpilot @args
    if ($LASTEXITCODE) { throw "kubectl failed: $args" }
}

Get-VerifiedFile 'https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-windows-amd64' '.local\kind.exe' '4b22adaa135368c5a465d56bbd8e520cbea87272a06ca00b6078e7b81515c9fc'
Get-VerifiedFile 'https://github.com/argoproj/argo-rollouts/releases/download/v1.11.0/install.yaml' '.local\argo-install.yaml' '8ba1b15e22b4d1a38b12893af295fa803a925ac456aac8dda97f7149fdddcffc'
$clusters = kind get clusters
if ($LASTEXITCODE) { throw 'Start Docker Desktop in Linux mode.' }
if ($clusters -notcontains 'cloudpilot') {
    kind create cluster --name cloudpilot --kubeconfig $env:KUBECONFIG --wait 120s
    if ($LASTEXITCODE) { throw 'Cluster creation failed' }
} elseif (!(Test-Path $env:KUBECONFIG)) {
    throw 'A cloudpilot cluster already exists without a workspace kubeconfig. Verify ownership before reusing it.'
}

$argo = Invoke-CloudPilotKubectl get crd applications.argoproj.io --ignore-not-found -o name
if ($argo -and (Invoke-CloudPilotKubectl -n argocd get application cloudpilot --ignore-not-found -o name)) {
    Write-Host 'Argo CD manages the checkout and traffic pods. Leaving their manifests unchanged.'
    Invoke-CloudPilotKubectl -n argocd get application cloudpilot
    return
}
foreach ($ns in 'cloudpilot','argo-rollouts') {
    $exists = Invoke-CloudPilotKubectl get namespace $ns --ignore-not-found -o name
    if (!$exists) { Invoke-CloudPilotKubectl create namespace $ns }
}
Invoke-CloudPilotKubectl -n argo-rollouts apply --server-side -f .local\argo-install.yaml
Invoke-CloudPilotKubectl -n argo-rollouts rollout status deployment/argo-rollouts --timeout=180s
foreach ($version in 'v1','v2','faulty') {
  docker build --quiet --provenance=false --build-arg "RELEASE=$version" -f Dockerfile.checkout -t "cloudpilot-checkout:$version" .
  if ($LASTEXITCODE) {throw "Build failed for $version"}
  kind load docker-image "cloudpilot-checkout:$version" --name cloudpilot
  if ($LASTEXITCODE) {throw "Image load failed for $version"}
}
Invoke-CloudPilotKubectl -n cloudpilot apply -f deploy/live
Invoke-CloudPilotKubectl -n cloudpilot rollout status deployment/prometheus --timeout=180s
Invoke-CloudPilotKubectl -n cloudpilot rollout status deployment/traffic --timeout=120s
Invoke-CloudPilotKubectl -n cloudpilot wait --for=jsonpath='{.status.phase}'=Healthy rollout/checkout --timeout=180s
Invoke-CloudPilotKubectl -n cloudpilot get pods
