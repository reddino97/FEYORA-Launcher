$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vswhere)) { throw 'Visual Studio Installer non trovato: installa il carico UWP.' }
$msbuild = & $vswhere -latest -products '*' -find 'MSBuild\Current\Bin\MSBuild.exe' | Select-Object -First 1
if (-not $msbuild) { throw 'MSBuild di Visual Studio non trovato.' }

$widgetProject = Join-Path $repo 'gamebar_widget\Feyora.GameBarWidget.csproj'

# Advance the widget AppX revision so Windows recognizes repeated local builds.
foreach ($manifestPath in @((Join-Path $repo 'gamebar_widget\Package.appxmanifest'))) {
    $manifestText = [IO.File]::ReadAllText($manifestPath)
    $identityMatch = [regex]::Match($manifestText, '<Identity\b[^>]*\bVersion="(?<major>\d+)\.(?<minor>\d+)\.(?<build>\d+)\.(?<revision>\d+)"')
    if (-not $identityMatch.Success) { throw "Versione AppX non trovata nel manifest: $manifestPath" }
    $major = [int]$identityMatch.Groups['major'].Value
    $minor = [int]$identityMatch.Groups['minor'].Value
    $build = [int]$identityMatch.Groups['build'].Value
    $revision = [int]$identityMatch.Groups['revision'].Value
    if ($revision -ge 65535) {
        if ($build -ge 65535) { throw "Versione AppX fuori limite nel manifest: $manifestPath" }
        $build++
        $revision = 0
    } else {
        $revision++
    }
    $nextVersion = '{0}.{1}.{2}.{3}' -f $major, $minor, $build, $revision
    $replacement = $identityMatch.Groups[0].Value.Substring(0, $identityMatch.Groups[0].Value.IndexOf('Version="') + 9) +
        $nextVersion + '"'
    $manifestText = $manifestText.Substring(0, $identityMatch.Index) + $replacement +
        $manifestText.Substring($identityMatch.Index + $identityMatch.Length)
    [IO.File]::WriteAllText($manifestPath, $manifestText, [System.Text.UTF8Encoding]::new($false))
    Write-Host "Versione AppX aggiornata: $nextVersion ($manifestPath)"
}

$temporaryPfx = Join-Path $env:TEMP ("FeyoraWidget-{0}.pfx" -f [Guid]::NewGuid().ToString('N'))
$password = [Guid]::NewGuid().ToString('N')
$securePassword = ConvertTo-SecureString $password -AsPlainText -Force
$certificate = New-SelfSignedCertificate -Type CodeSigningCert -Subject 'CN=FEYORA' `
    -CertStoreLocation 'Cert:\CurrentUser\My' -KeyExportPolicy Exportable -KeyLength 2048 -HashAlgorithm SHA256
try {
    Export-PfxCertificate -Cert $certificate -FilePath $temporaryPfx -Password $securePassword | Out-Null
    & $msbuild $widgetProject /restore /m /v:minimal `
        '/p:Configuration=Release' '/p:Platform=x64' '/p:AppxPackageSigningEnabled=true' `
        "/p:PackageCertificateKeyFile=$temporaryPfx" "/p:PackageCertificatePassword=$password"
    if ($LASTEXITCODE -ne 0) { throw "Build widget fallita (MSBuild $LASTEXITCODE)." }


    $generated = Get-ChildItem (Join-Path $repo 'gamebar_widget\AppPackages') -Directory -Filter '*_Test' |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $generated) { throw 'Cartella AppPackages del widget non generata.' }
    $destination = Join-Path $repo 'dist\FEYORA\components\GameBarWidget'
    $expectedRoot = [IO.Path]::GetFullPath($repo).TrimEnd('\') + '\'
    if (-not [IO.Path]::GetFullPath($destination).StartsWith($expectedRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Destinazione widget esterna al progetto.'
    }
    if (Test-Path -LiteralPath $destination) {
        Remove-Item -LiteralPath $destination -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $destination | Out-Null
    $packageFiles = Get-ChildItem -LiteralPath $generated.FullName -Force |
        Where-Object { $_.Name -notlike '*.appxsym' }
    foreach ($item in $packageFiles) {
        Copy-Item -LiteralPath $item.FullName -Destination $destination -Recurse -Force
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'install_gamebar_widget.ps1') -Destination (Join-Path $destination 'Install.ps1') -Force
    Write-Host "Widget FEYORA Game Bar pronto: $destination"
    Write-Host 'Impostazioni > Sistema > Installa estensione Game Bar avvia il setup per l''utente corrente.'
}
finally {
    Remove-Item -LiteralPath $temporaryPfx -Force -ErrorAction SilentlyContinue
    if ($certificate) {
        Remove-Item -LiteralPath ("Cert:\CurrentUser\My\{0}" -f $certificate.Thumbprint) -Force -ErrorAction SilentlyContinue
    }
}
