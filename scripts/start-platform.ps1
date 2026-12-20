#Requires -Version 7.3
param([switch]$PrepareImages)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
$env:DOCKER_CONTEXT = 'desktop-linux'
if (!(Test-Path .venv/Scripts/python.exe)) { throw 'Run uv sync --locked first.' }
& .venv/Scripts/python.exe -c "from portal.cluster import local_only; local_only()"
if ($PrepareImages) {
    $kind = if (Test-Path .local/kind.exe) { "$PWD\.local\kind.exe" } else { (Get-Command kind).Source }
    foreach ($v in @('v1','v2','sre')) {
        $tag = if ($v -eq 'sre') { 'cloudpilot-sre:local' } else { "cloudpilot-checkout:$v" }
        docker build --provenance=false -f Dockerfile.checkout --build-arg "RELEASE=$v" -t $tag .
        & $kind load docker-image $tag --name cloudpilot
    }
    docker build --provenance=false -t cloudpilot:local .
    & $kind load docker-image cloudpilot:local --name cloudpilot
}
npm --prefix web ci --no-audit --no-fund
npm --prefix web run build:platform
& .venv/Scripts/python.exe -m portal
