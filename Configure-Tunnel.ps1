[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}$')]
    [string]$TunnelId
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'This launcher uses Windows DPAPI and must run on Windows.' }
$runtimePath = Join-Path $PSScriptRoot '.runtime'
$runtimeDirectory = New-Item -ItemType Directory -Path $runtimePath -Force
if ($runtimeDirectory.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'The runtime directory must be a local directory, not a link.' }
$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$systemSid = New-Object System.Security.Principal.SecurityIdentifier('S-1-5-18')
$allowedSids = @($currentSid.Value, $systemSid.Value)
$fullRights = [System.Security.AccessControl.FileSystemRights]::FullControl
$inheritance = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
$runtimeAcl = [System.IO.FileSystemAclExtensions]::GetAccessControl($runtimeDirectory, [System.Security.AccessControl.AccessControlSections]::Access)
$rules = @($runtimeAcl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
$privateRules = @($rules | Where-Object {
    -not $_.IsInherited -and $_.IdentityReference.Value -in $allowedSids -and
    $_.FileSystemRights -eq $fullRights -and $_.InheritanceFlags -eq $inheritance -and
    $_.PropagationFlags -eq 'None' -and $_.AccessControlType -eq 'Allow'
})
if (-not $runtimeAcl.AreAccessRulesProtected -or $rules.Count -ne 2 -or
    @($privateRules.IdentityReference.Value | Select-Object -Unique).Count -ne 2) {
    $runtimeAcl.SetAccessRuleProtection($true, $false)
    foreach ($rule in $runtimeAcl.GetAccessRules($true, $false, [System.Security.Principal.SecurityIdentifier])) {
        $runtimeAcl.RemoveAccessRuleSpecific($rule)
    }
    foreach ($sid in @($currentSid, $systemSid)) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new($sid, $fullRights, $inheritance, 'None', 'Allow')
        $runtimeAcl.AddAccessRule($rule)
    }
    [System.IO.FileSystemAclExtensions]::SetAccessControl($runtimeDirectory, $runtimeAcl)
}
while ($true) {
    $secureKey = Read-Host 'Paste the OpenAI SECRET KEY (starts with sk-, hidden)' -AsSecureString
    try {
        $keyText = [System.Net.NetworkCredential]::new('', $secureKey).Password
        if ($keyText -notmatch '^sk-[A-Za-z0-9_-]+$') {
            Write-Warning 'Use the secret key from Create secret key. The tunnel_ ID is already configured.'
            continue
        }
        $secureKey | ConvertFrom-SecureString | Set-Content -LiteralPath (Join-Path $runtimePath 'runtime-key.dpapi') -Encoding ASCII
        @{ tunnelId = $TunnelId } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimePath 'settings.json') -Encoding UTF8
        break
    } finally {
        $keyText = $null
        $secureKey.Dispose()
    }
}
Write-Host 'Tunnel ID saved. The runtime key is encrypted with Windows DPAPI for this Windows user.'
Write-Host 'Run .\Manage-Tunnel.ps1 -Action Start to connect.'
