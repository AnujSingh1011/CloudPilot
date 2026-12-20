# Keep these forwards bound to the Windows loopback interface.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$env:KUBECONFIG = "$PWD\.local\kubeconfig"
if (!(Test-Path $env:KUBECONFIG)) { throw 'Run start-live.ps1 first.' }
foreach ($pair in @('traffic,8780:80','prometheus,9095:9090')) {
  $name, $mapping=$pair.Split(',')
  $port = [int]$mapping.Split(':')[0]
  if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
      Write-Warning "Port $port already in use. Skipping $name."
      continue
  }
  $process = Start-Process -FilePath (Get-Command kubectl.exe).Source -ArgumentList '--context','kind-cloudpilot','-n','cloudpilot','port-forward',"service/$name",$mapping,'--address','127.0.0.1' -WindowStyle Hidden -RedirectStandardError "$PWD\.local\$name.err" -RedirectStandardOutput "$PWD\.local\$name.out" -PassThru
  Start-Sleep -Seconds 1
  if ($process.HasExited) { throw (Get-Content ".local\$name.err" -Raw) }
  Write-Host "$name http://127.0.0.1:$port/ (kubectl PID $($process.Id))"
}
