[CmdletBinding()]
param(
    [ValidateSet('Build', 'Test', 'Login', 'Check', 'Serve')]
    [string]$Action = 'Check',
    [Guid]$ClientId
)
$ErrorActionPreference = 'Stop'
$composeFile = Join-Path $PSScriptRoot 'compose.yaml'
if (-not (Test-Path -LiteralPath $composeFile)) { throw 'compose.yaml is missing.' }
$composeArgs = @('compose', '--project-directory', $PSScriptRoot, '-f', $composeFile)
switch ($Action) {
    'Build' { & docker @composeArgs build todo }
    'Test' { & docker @composeArgs run --rm --no-deps -T --entrypoint python todo -m unittest -v }
    'Login' {
        if ($ClientId -eq [Guid]::Empty) { throw 'Pass -ClientId with the Application (client) ID of your Microsoft app registration.' }
        & docker @composeArgs run --rm --no-deps -T todo login --client-id $ClientId.ToString() --tenant consumers
    }
    'Check' { & docker @composeArgs run --rm --no-deps -T todo check }
    'Serve' { & docker @composeArgs run --rm --no-deps -T todo serve }
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
