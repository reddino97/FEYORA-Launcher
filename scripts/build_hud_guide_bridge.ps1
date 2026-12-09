param()
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vsRoot = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsRoot) { throw 'Visual Studio C++ Build Tools non trovati.' }
$toolsets = Get-ChildItem -LiteralPath (Join-Path $vsRoot 'VC\Tools\MSVC') -Directory | Sort-Object { [version]$_.Name } -Descending
$toolset = $toolsets | Where-Object { Test-Path (Join-Path $_.FullName 'bin\Hostx64\x64\cl.exe') } | Select-Object -First 1
if (-not $toolset) { throw 'Installa il workload Desktop development with C++ di Visual Studio.' }
$kitsRoot = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10'
$kit = Get-ChildItem -LiteralPath (Join-Path $kitsRoot 'Include') -Directory | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1
if (-not $kit) { throw 'Windows SDK non trovato.' }
$sdkInclude = Join-Path $kitsRoot ('Include\' + $kit.Name)
$sdkLib = Join-Path $kitsRoot ('Lib\' + $kit.Name)
$vcRoot = $toolset.FullName
$env:PATH = @((Join-Path $vcRoot 'bin\Hostx64\x64'), $env:PATH) -join ';'
$env:INCLUDE = @((Join-Path $vcRoot 'include'), (Join-Path $sdkInclude 'ucrt'), (Join-Path $sdkInclude 'shared'), (Join-Path $sdkInclude 'um')) -join ';'
$env:LIB = @((Join-Path $vcRoot 'lib\x64'), (Join-Path $sdkLib 'ucrt\x64'), (Join-Path $sdkLib 'um\x64')) -join ';'
$buildDir = Join-Path $repo 'build'
New-Item -ItemType Directory -Force -Path $buildDir | Out-Null
$cl = Join-Path $vcRoot 'bin\Hostx64\x64\cl.exe'
$source = Join-Path $repo 'guide_input_bridge.cpp'
$output = Join-Path $buildDir 'guide_input_bridge.dll'
$lib = Join-Path $sdkLib 'um\x64\GameInput.lib'
Push-Location $buildDir
try {
    & $cl /nologo /std:c++17 /EHsc /LD $source $lib /link ("/OUT:" + $output)
    $buildExit = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($buildExit -ne 0) { exit $buildExit }
Write-Host "[HUD] Bridge GameInput compilato: $output"
