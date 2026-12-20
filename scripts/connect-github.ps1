# Switch the existing lab to the hosted deployment branch once the first release exists.
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+$')]
    [string]$Repository,
    [switch]$PublicRepository,
    [switch]$PublicImage,
    [switch]$Preview
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
if (!(Test-Path $env:KUBECONFIG)) { throw 'Missing CloudPilot cluster.' }
$repoUrl = "https://github.com/$Repository.git"
$local = 'http://manifest-git.cloudpilot.svc.cluster.local/cgi-bin/git/cloudpilot.git'
$desired = (Get-Content gitops/application.yaml -Raw).Replace($local, $repoUrl)
$cluster = @('--context','kind-cloudpilot')
if ($Preview) {
    $desired | kubectl @cluster apply --dry-run=server -f -
    exit $LASTEXITCODE
}
$source = kubectl @cluster -n argocd get application cloudpilot -o jsonpath='{.spec.source.repoURL}'
if ($source -ne $local -and $source -ne $repoUrl) { throw 'Unexpected Argo CD source' }
if (!$PublicRepository) {
    $registered = kubectl @cluster -n argocd get secret cloudpilot-github -o jsonpath='{.data.url}'
    if ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($registered)) -ne $repoUrl) {
        throw 'The Argo CD repository secret must match the requested GitHub repository.'
    }
}
if (!$PublicImage) {
    $type = kubectl @cluster -n cloudpilot get secret ghcr-cloudpilot -o jsonpath='{.type}'
    if ($type -ne 'kubernetes.io/dockerconfigjson') { throw 'Missing GHCR pull configuration.' }
}
$desired | kubectl @cluster apply -f -
kubectl @cluster -n argocd annotate application cloudpilot argocd.argoproj.io/refresh=hard --overwrite
$deadline = (Get-Date).AddMinutes(5)
do {
    Start-Sleep -Seconds 3
    $app = kubectl @cluster -n argocd get application cloudpilot -o json | ConvertFrom-Json
    $state = $app.status
    if ($state.conditions) { $state.conditions | Select-Object type,message }
    if ($state.sync.comparedTo.source.repoURL -eq $repoUrl -and $state.sync.status -eq 'Synced' -and $state.health.status -eq 'Healthy') {
        $image = kubectl @cluster -n cloudpilot get rollout checkout -o jsonpath='{.spec.template.spec.containers[0].image}'
        if ($image.StartsWith("ghcr.io/$($Repository.ToLowerInvariant())-checkout@sha256:")) {
            Write-Host "Synced $($state.sync.revision) at $image"
            exit 0
        }
    }
} while ((Get-Date) -lt $deadline)
throw 'GitHub sync did not reach a healthy digest. Check Argo CD conditions and registry access.'
