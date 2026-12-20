#Requires -Version 7.3
param([ValidateSet('Install','Connect','Check','Drill')][string]$Action='Check')
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '..')
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
$ctx = @('--context','kind-cloudpilot')
$ns = 'cloudpilot-monitoring'
if ((kubectl @ctx config view --minify -o jsonpath='{.clusters[0].cluster.server}') -notmatch '^https://127[.]0[.]0[.]1:[0-9]+$') {
    throw 'Expected the loopback Kind API created by start-live.ps1.'
}
kubectl @ctx -n cloudpilot get svc checkout-pods -o name
if ($Action -eq 'Install') {
    kubectl @ctx apply -k deploy/monitoring
}
kubectl @ctx -n $ns rollout status deployment/monitoring --timeout=180s
if ($Action -eq 'Connect') {
    $url = 'http://127.0.0.1:3300'
    $endpoint = "$url/api/dashboards/uid/cloudpilot-checkout"
    # A forward to a replaced pod can still listen until its first failed request.
    if (Get-NetTCPConnection -State Listen -LocalPort 3300 -ErrorAction SilentlyContinue) {
        try {
            $current = Invoke-RestMethod $endpoint -TimeoutSec 5
            if ($current.dashboard.uid -eq 'cloudpilot-checkout') {
                Write-Host "$url/d/cloudpilot-checkout"
                return
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (Get-NetTCPConnection -State Listen -LocalPort 3300 -ErrorAction SilentlyContinue) {
        throw 'Port 3300 already in use. Check its owner before reconnecting.'
    } else {
        $process = Start-Process -FilePath (Get-Command kubectl.exe).Source -WindowStyle Hidden -PassThru `
            -ArgumentList ($ctx + @('-n',$ns,'port-forward','deployment/monitoring','3300:3000','--address','127.0.0.1')) `
            -RedirectStandardError "$PWD\.local\monitoring.err" -RedirectStandardOutput "$PWD\.local\monitoring.out"
        Start-Sleep -Seconds 2
        if ($process.HasExited) { throw (Get-Content .local/monitoring.err -Raw) }
        Write-Host "kubectl PID $($process.Id)"
    }
    $board = Invoke-RestMethod $endpoint -TimeoutSec 10
    if ($board.dashboard.uid -ne 'cloudpilot-checkout') { throw 'Unexpected listener on port 3300.' }
    Write-Host "$url/d/cloudpilot-checkout"
} else {
    Get-Content scripts/check-monitoring.py -Raw | kubectl @ctx -n $ns exec -i deployment/monitoring -c receiver -- python -IBu - $Action
}
