param(
    [string]$Distro = 'Ubuntu',
    [string]$Cache = 'C:\Users\Joe\NOMAD\cache',
    [string]$Output = 'C:\Users\Joe\NOMAD\output'
)
$ErrorActionPreference = 'Stop'
$installPath = Join-Path $env:LOCALAPPDATA 'NOMAD\bin'
$builder = & wsl.exe -d $Distro --exec wslpath -a -u (Join-Path $PSScriptRoot 'nomad')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& wsl.exe -d $Distro --exec test -x $builder
if ($LASTEXITCODE -ne 0) { throw "Linux builder is unavailable at $builder" }

$distroInfo = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss\*' |
    Where-Object { $_.DistributionName -eq $Distro } | Select-Object -First 1
if (!$distroInfo) { throw "WSL distribution $Distro is not registered for this user" }
$basePath = $distroInfo.BasePath -replace '^(\\\\[?.]\\)', ''
$driveRoot = [IO.Path]::GetPathRoot($basePath)
$wslVolume = & wsl.exe -d $Distro --exec wslpath -a -u $driveRoot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$fullCache = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Cache)
$fullOutput = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)

New-Item -Force -ItemType Directory -Path $installPath | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'builder\nomad.ps1') -Destination $installPath
@{ distro = $Distro; builder = $builder; cache = $fullCache; output = $fullOutput; wslVolume = $wslVolume } |
    ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $installPath 'config.json')

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (($userPath -split ';') -notcontains $installPath) {
    [Environment]::SetEnvironmentVariable('Path', (($userPath, $installPath | Where-Object { $_ }) -join ';'), 'User')
}
if (($env:Path -split ';') -notcontains $installPath) { $env:Path += ";$installPath" }
Write-Output "Installed $(Join-Path $installPath 'nomad.ps1')"
