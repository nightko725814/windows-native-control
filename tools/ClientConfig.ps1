# Emit configuration only. No files, permissions or client settings are changed.
param(
    [string]$Python = (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'),
    [string]$Installation = (Join-Path $env:LOCALAPPDATA 'NativeControl\app'),
    [ValidateSet('JSON','TOML','DSH')][string]$Format = 'JSON'
)
$ErrorActionPreference = 'Stop'
$exe = (Get-Item -LiteralPath $Python).FullName
$entry = (Get-Item -LiteralPath (Join-Path $Installation 'scripts\native_realtime_mcp.py')).FullName
if ($Format -eq 'TOML') {
    '[mcp_servers.native-realtime-control]'
    'command = ' + (ConvertTo-Json -InputObject $exe -Compress)
    'args = [' + (ConvertTo-Json -InputObject $entry -Compress) + ']'
} elseif ($Format -eq 'DSH') {
    'native-realtime-control:'
    '  transport: stdio'
    '  command: ' + (ConvertTo-Json -InputObject $exe -Compress)
    '  args: [' + (ConvertTo-Json -InputObject $entry -Compress) + ']'
} else {
    @{mcpServers=@{'native-realtime-control'=@{command=$exe; args=@($entry)}}} | ConvertTo-Json -Depth 6
}
