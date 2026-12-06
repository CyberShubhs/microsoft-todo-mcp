[CmdletBinding()]
param(
    [ValidateSet('Start', 'Status', 'Stop', 'Doctor')]
    [string]$Action = 'Status'
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'This launcher uses Windows DPAPI and must run on Windows.' }
$runtimePath = Join-Path $PSScriptRoot '.runtime'
$clientPath = Join-Path $PSScriptRoot 'tools\tunnel-client\tunnel-client.exe'
$profilePath = Join-Path $runtimePath 'profiles'
$settingsPath = Join-Path $runtimePath 'settings.json'
if (-not (Test-Path -LiteralPath $clientPath)) { throw 'The verified official tunnel-client executable is missing.' }
if (-not (Test-Path -LiteralPath $settingsPath)) { throw 'Run Configure-Tunnel.ps1 with your tunnel ID first.' }
$settings = Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json
if ($settings.tunnelId -notmatch '^tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}$') { throw 'The saved tunnel ID is invalid.' }
$priorConfig = $env:XDG_CONFIG_HOME
$priorCache = $env:XDG_CACHE_HOME
$priorState = $env:TUNNEL_CLIENT_STATE_DIR
$priorKey = $env:CONTROL_PLANE_API_KEY
try {
    $env:XDG_CONFIG_HOME = Join-Path $runtimePath 'config'
    $env:XDG_CACHE_HOME = Join-Path $runtimePath 'cache'
    $env:TUNNEL_CLIENT_STATE_DIR = Join-Path $runtimePath 'state'
    if ($Action -in @('Start', 'Doctor')) {
        $encryptedKey = Get-Content -LiteralPath (Join-Path $runtimePath 'runtime-key.dpapi') -Raw
        $secureKey = $encryptedKey.Trim() | ConvertTo-SecureString
        $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
        try {
            $keyText = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
            if ($keyText -notmatch '^sk-[A-Za-z0-9_-]+$') { throw 'The saved value is not an OpenAI secret key. Run Configure-Tunnel.ps1 again.' }
            $env:CONTROL_PLANE_API_KEY = $keyText
        }
        finally {
            $keyText = $null
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
            $secureKey.Dispose()
        }
    }
    switch ($Action) {
        'Start' {
            $dockerPath = (Get-Command docker.exe -ErrorAction Stop).Source -replace '\\', '/'
            $projectPath = $PSScriptRoot -replace '\\', '/'
            $composePath = (Join-Path $PSScriptRoot 'compose.yaml') -replace '\\', '/'
            $mcpCommand = '"' + $dockerPath + '" compose --project-directory "' + $projectPath + '" -f "' + $composePath + '" run --rm --no-deps -T todo serve'
            & $clientPath runtimes connect --alias microsoft-todo --tunnel-id $settings.tunnelId --runtime-api-key env:CONTROL_PLANE_API_KEY --mcp-command $mcpCommand --profile microsoft-todo --profile-dir $profilePath
            if ($LASTEXITCODE -ne 0) { throw 'The managed tunnel did not start.' }
            & $clientPath runtimes status microsoft-todo --json
        }
        'Status' { & $clientPath runtimes status microsoft-todo --json }
        'Stop' { & $clientPath runtimes stop microsoft-todo }
        'Doctor' { & $clientPath doctor --profile microsoft-todo --profile-dir $profilePath --explain }
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    $env:XDG_CONFIG_HOME = $priorConfig
    $env:XDG_CACHE_HOME = $priorCache
    $env:TUNNEL_CLIENT_STATE_DIR = $priorState
    $env:CONTROL_PLANE_API_KEY = $priorKey
}
