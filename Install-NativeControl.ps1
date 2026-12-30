param(
    [string]$Python="python",
    [string]$Destination=(Join-Path $env:USERPROFILE ".codex\skills\windows-native-control"),
    [switch]$CheckOnly
)
$ErrorActionPreference="Stop"
$source=(Resolve-Path -LiteralPath $PSScriptRoot).Path
$dest=[IO.Path]::GetFullPath($Destination)
$checker=Join-Path $source "scripts\install_selftest.py"
if(-not (Test-Path -LiteralPath $checker -PathType Leaf)){throw "Invalid Native Control package"}
$preRaw=& $Python $checker
if($LASTEXITCODE -ne 0){$preRaw; throw "Compatibility check blocked. Resolve the reported dependencies or OS issue."}
$pre=($preRaw -join [Environment]::NewLine) | ConvertFrom-Json
if($pre.status -ne "ready_for_live_test"){throw "Read-only compatibility check did not pass"}
if($CheckOnly){$preRaw;return}
if($source -ne $dest -and (Test-Path -LiteralPath $dest)){throw "Existing installation detected; no overwrite. Choose a new location or review the upgrade separately."}
Write-Host "Native Control will now open a disposable compatibility fixture for each monitor. Input occurs only after you press Start. Cancel to stop installation."
$verified=@()
for($i=0;$i -lt $pre.displays.Count;$i++){
    $raw=& $Python $checker --live --monitor-index $i
    if($LASTEXITCODE -ne 0){$raw;throw "Live compatibility check declined or failed; installation stopped."}
    $result=($raw -join [Environment]::NewLine) | ConvertFrom-Json
    if($result.status -ne "passed" -or -not $result.live_verified -or $result.fingerprint -ne $pre.fingerprint -or $result.live_check.monitor_index -ne $i){throw "Live check mismatch; installation stopped."}
    $verified+= $i
}
if($source -ne $dest){
    $parent=Split-Path -Parent $dest
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    New-Item -ItemType Directory -Path $dest | Out-Null
    foreach($name in @("SKILL.md","scripts","agents","references","Install-NativeControl.ps1")){
        $item=Join-Path $source $name
        if(Test-Path -LiteralPath $item){Copy-Item -LiteralPath $item -Destination $dest -Recurse}
    }
}
$reportDir=Join-Path $env:LOCALAPPDATA "NativeControl"
New-Item -ItemType Directory -Path $reportDir -Force | Out-Null
$reportPath=Join-Path $reportDir "installation-check.json"
@{status="passed";fingerprint=$pre.fingerprint;verified_monitors=$verified;windows=$pre.windows_version;completed_utc=(Get-Date).ToUniversalTime().ToString('o')} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $reportPath -Encoding UTF8
Write-Host "Compatibility checks passed. Skill is ready. Existing Codex/MCP approvals were not changed. MCP registration is a separate user-controlled setup."
