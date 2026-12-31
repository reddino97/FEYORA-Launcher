$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$serverPath = Join-Path $repo 'server.py'
$installerPath = Join-Path $repo 'installer.iss'
$utf8 = [System.Text.UTF8Encoding]::new($false)

$serverText = [System.IO.File]::ReadAllText($serverPath)
$installerText = [System.IO.File]::ReadAllText($installerPath)
$serverMatch = [regex]::Match($serverText, '(?m)^APP_VERSION\s*=\s*"(?<major>\d+)\.(?<minor>\d+)\.(?<patch>\d+)"\s*$')
$installerMatch = [regex]::Match($installerText, '(?m)^#define AppVersion "(?<version>\d+\.\d+\.\d+)"\s*$')
$serverDateMatch = [regex]::Match($serverText, '(?m)^APP_BUILD_DATE\s*=\s*"(?<date>\d{8})"\s*$')
$installerDateMatch = [regex]::Match($installerText, '(?m)^#define AppBuildDate "(?<date>\d{8})"\s*$')
if (-not $serverMatch.Success) { throw 'APP_VERSION non trovata o in formato inatteso in server.py.' }
if (-not $installerMatch.Success) { throw 'AppVersion non trovata o in formato inatteso in installer.iss.' }
if (-not $serverDateMatch.Success) { throw 'APP_BUILD_DATE non trovata o in formato inatteso in server.py.' }
if (-not $installerDateMatch.Success) { throw 'AppBuildDate non trovata o in formato inatteso in installer.iss.' }

$currentVersion = '{0}.{1}.{2}' -f $serverMatch.Groups['major'].Value,
    $serverMatch.Groups['minor'].Value, $serverMatch.Groups['patch'].Value
if ($installerMatch.Groups['version'].Value -ne $currentVersion) {
    throw "Versioni non allineate: server.py=$currentVersion, installer.iss=$($installerMatch.Groups['version'].Value)."
}
$buildDate = Get-Date -Format 'ddMMyyyy'

$major = [int]$serverMatch.Groups['major'].Value
$minor = [int]$serverMatch.Groups['minor'].Value
$patch = [int]$serverMatch.Groups['patch'].Value
if ($patch -lt 65535) {
    $patch++
} elseif ($minor -lt 65535) {
    $minor++
    $patch = 0
} else {
    $major++
    $minor = 0
    $patch = 0
}
$nextVersion = '{0}.{1}.{2}' -f $major, $minor, $patch

$serverUpdated = $serverText.Substring(0, $serverMatch.Index) +
    ('APP_VERSION = "{0}"' -f $nextVersion) +
    $serverText.Substring($serverMatch.Index + $serverMatch.Length)
$serverUpdated = [regex]::Replace($serverUpdated, '(?m)^APP_BUILD_DATE\s*=\s*"\d{8}"\s*$', ('APP_BUILD_DATE = "{0}"' -f $buildDate), 1)
$installerUpdated = $installerText.Substring(0, $installerMatch.Index) +
    ('#define AppVersion "{0}"' -f $nextVersion) +
    $installerText.Substring($installerMatch.Index + $installerMatch.Length)
$installerUpdated = [regex]::Replace($installerUpdated, '(?m)^#define AppBuildDate "\d{8}"\s*$', ('#define AppBuildDate "{0}"' -f $buildDate), 1)

[System.IO.File]::WriteAllText($serverPath, $serverUpdated, $utf8)
[System.IO.File]::WriteAllText($installerPath, $installerUpdated, $utf8)
Write-Host "Versione FEYORA: $currentVersion -> $nextVersion (build $buildDate)"
