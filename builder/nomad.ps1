param(
    [Parameter(Position=0, Mandatory=$true)]
    [ValidateSet('prepare', 'fetch', 'build', 'verify')]
    [string]$Action,
    [string]$Cache,
    [string]$Output,
    [string]$Iso,
    [ValidateSet('install', 'boot')]
    [string]$VerifyPhase = 'install',
    [long]$VerifyTargetBytes
)
$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'config.json') | ConvertFrom-Json
$linuxArgs = @($Action)
$paths = [ordered]@{
    '--cache' = $(if ($Cache) { $Cache } else { $config.cache })
    '--output' = $(if ($Output) { $Output } else { $config.output })
    '--iso' = $Iso
}
foreach ($entry in $paths.GetEnumerator()) {
    if (!$entry.Value) { continue }
    $windowsPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($entry.Value)
    $linuxPath = & wsl.exe -d $config.distro --exec wslpath -a -u $windowsPath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $linuxArgs += @($entry.Key, $linuxPath)
}
$linuxArgs += @('--wsl-volume', $config.wslVolume)
if ($Action -eq 'verify') {
    $linuxArgs += @('--verify-phase', $VerifyPhase)
    if ($PSBoundParameters.ContainsKey('VerifyTargetBytes')) {
        $linuxArgs += @('--verify-target-bytes', [string]$VerifyTargetBytes)
    }
}
& wsl.exe -d $config.distro --exec $config.builder @linuxArgs
exit $LASTEXITCODE
