#Requires -Version 7.3
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
if ($env:GITHUB_ACTIONS -eq 'true') { throw 'Use the local runner outside GitHub Actions.' }
if (!(Test-Path .venv/Scripts/python.exe)) { throw 'Run uv sync --locked first.' }
$ctx = @('--context','kind-cloudpilot')
if ((kubectl @ctx config view --minify -o jsonpath='{.clusters[0].cluster.server}') -notmatch '^https://127[.]0[.]0[.]1:[0-9]+$') {
    throw 'Expected a local Kind API. Start the CloudPilot lab first.'
}
kubectl @ctx get node cloudpilot-control-plane -o name
$kind = if (Test-Path .local/kind.exe) { "$PWD\.local\kind.exe" } else { (Get-Command kind).Source }
docker build --provenance=false -f Dockerfile.checkout --build-arg RELEASE=sre -t cloudpilot-sre:local .
& $kind load docker-image cloudpilot-sre:local --name cloudpilot
& .venv/Scripts/python.exe -m reliability
