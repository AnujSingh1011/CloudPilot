# Interactive, local provisioning for a private GitHub repository and private GHCR image.
# Inputs are read without echo. Apply Secrets over stdin, never as CLI arguments.
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+$')]
    [string]$Repository,
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-zA-Z0-9-]+$')]
    [string]$GitHubUser
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
if (!(Test-Path $env:KUBECONFIG)) {throw 'Missing local cluster'}
kubectl --context kind-cloudpilot -n argocd get application cloudpilot
function ConvertTo-Base64Text([string]$Text) {
    [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))
}
function Set-CloudPilotSecret($Name, $Namespace, $Type, $Labels, $Data) {
    $secret = @{
        apiVersion = 'v1'
        kind = 'Secret'
        metadata = @{ name = $Name; namespace = $Namespace; labels = $Labels }
        type = $Type
        data = $Data
    }
    $secret | ConvertTo-Json -Depth 6 -Compress |
        kubectl --context kind-cloudpilot -n $Namespace apply --server-side -f -
    if ($LASTEXITCODE) { throw "Could not register $Name" }
}
$git = Read-Host 'Read-only GitHub token for the deployment repository' -AsSecureString
$pull = Read-Host 'GHCR token with read:packages' -AsSecureString
try {
    if (!$git.Length -or !$pull.Length) { throw 'Both tokens are required.' }
    $credentials = [pscredential]::new($GitHubUser, $git)
    Set-CloudPilotSecret 'cloudpilot-github' 'argocd' 'Opaque' @{'argocd.argoproj.io/secret-type'='repository'} @{
        type = ConvertTo-Base64Text 'git'
        project = ConvertTo-Base64Text 'cloudpilot'
        url = ConvertTo-Base64Text "https://github.com/$Repository.git"
        username = ConvertTo-Base64Text $GitHubUser
        password = ConvertTo-Base64Text $credentials.GetNetworkCredential().Password
    }
    $credentials = [pscredential]::new($GitHubUser, $pull)
    $auth = ConvertTo-Base64Text ($GitHubUser + ':' + $credentials.GetNetworkCredential().Password)
    $config = @{auths = @{'ghcr.io' = @{auth = $auth}}} | ConvertTo-Json -Depth 5 -Compress
    Set-CloudPilotSecret 'ghcr-cloudpilot' 'cloudpilot' 'kubernetes.io/dockerconfigjson' @{} @{
        '.dockerconfigjson' = ConvertTo-Base64Text $config
    }
} finally {
    $git.Dispose()
    $pull.Dispose()
    $credentials = $auth = $config = $null
}
