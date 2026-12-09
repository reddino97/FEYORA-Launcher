param([Parameter(Mandatory = $true)][string]$SdkRoot)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$sdk = (Resolve-Path $SdkRoot).Path
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vsRoot = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsRoot) { throw 'Visual Studio C++ Build Tools non trovati.' }

$toolsets = Get-ChildItem -LiteralPath (Join-Path $vsRoot 'VC\Tools\MSVC') -Directory | Sort-Object { [version]$_.Name } -Descending
$toolset = $toolsets | Where-Object { Test-Path (Join-Path $_.FullName 'bin\Hostx64\x64\cl.exe') } | Select-Object -First 1
if (-not $toolset) { throw 'Installa il workload Desktop development with C++ di Visual Studio.' }
$kitsRoot = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10'
$kit = Get-ChildItem -LiteralPath (Join-Path $kitsRoot 'Include') -Directory | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1
if (-not $kit) { throw 'Windows SDK non trovato.' }
$kitVersion = $kit.Name
$vcRoot = $toolset.FullName
$sdkInclude = Join-Path $kitsRoot ('Include\' + $kitVersion)
$sdkLib = Join-Path $kitsRoot ('Lib\' + $kitVersion)
$env:PATH = @(
    (Join-Path $vcRoot 'bin\Hostx64\x64'),
    (Join-Path $kitsRoot ('bin\' + $kitVersion + '\x64')),
    $env:PATH
) -join ';'
$env:INCLUDE = @(
    (Join-Path $vcRoot 'include'),
    (Join-Path $vcRoot 'ATLMFC\include'),
    (Join-Path $sdkInclude 'ucrt'),
    (Join-Path $sdkInclude 'shared'),
    (Join-Path $sdkInclude 'um'),
    (Join-Path $sdkInclude 'winrt'),
    (Join-Path $sdkInclude 'cppwinrt')
) -join ';'
$env:LIB = @(
    (Join-Path $vcRoot 'lib\x64'),
    (Join-Path $vcRoot 'ATLMFC\lib\x64'),
    (Join-Path $sdkLib 'ucrt\x64'),
    (Join-Path $sdkLib 'um\x64')
) -join ';'

$buildDir = Join-Path $repo 'build'
New-Item -ItemType Directory -Force -Path $buildDir | Out-Null
$cl = Join-Path $vcRoot 'bin\Hostx64\x64\cl.exe'
$source = Join-Path $repo 'discord_social_bridge.cpp'
$library = Join-Path $sdk 'lib\release\discord_partner_sdk.lib'
$output = Join-Path $buildDir 'discord_bridge.dll'
& $cl /nologo /std:c++20 /EHsc /O2 /LD ("/Fo" + (Join-Path $buildDir 'discord_social_bridge.obj')) ("/I" + (Join-Path $sdk 'include')) $source $library /link ("/OUT:" + $output) ("/IMPLIB:" + (Join-Path $buildDir 'discord_bridge.lib'))
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Set-Content -LiteralPath (Join-Path $buildDir 'discord_social_enabled.flag') -Value 'enabled' -Encoding ascii
Write-Host "[Discord] Bridge compilato: $output"
