# Copied beside the signed MSIX and its Dependencies folder by the widget build.
$ErrorActionPreference = 'Stop'
$resultCode = 0
$transcribing = $false
$logFile = Join-Path $env:LOCALAPPDATA 'FEYORA\logs\gamebar-install.log'
try {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logFile) | Out-Null
    Start-Transcript -Path $logFile -Force | Out-Null
    $transcribing = $true
    $packages = @(Get-ChildItem -LiteralPath $PSScriptRoot -Filter 'Feyora.GameBarWidget_*_x64.msix')
    if ($packages.Count -ne 1) { throw 'Serve esattamente un pacchetto FEYORA x64 nella cartella del widget.' }
    $package = $packages[0]
    $certificatePath = [IO.Path]::ChangeExtension($package.FullName, '.cer')
    if (-not (Test-Path -LiteralPath $certificatePath)) { throw 'Certificato del pacchetto non trovato.' }
    $signingCertificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new($certificatePath)
    if ($signingCertificate.Subject -ne 'CN=FEYORA') { throw 'Il certificato non appartiene a FEYORA.' }
    if ($signingCertificate.NotAfter -lt (Get-Date)) { throw 'Certificato scaduto: occorre una nuova build del widget.' }
    $thumbprint = $signingCertificate.Thumbprint
    if (-not (Test-Path -LiteralPath "Cert:\LocalMachine\TrustedPeople\$thumbprint")) {
        Write-Host 'Windows richiedera il consenso amministratore per il certificato FEYORA.'
        Write-Host 'Solo questo passaggio e elevato; il widget viene installato per il tuo utente.'
        $quotedCertificate = "'" + $certificatePath.Replace("'", "''") + "'"
        $trustCommand = @"
`$ErrorActionPreference = 'Stop'
try {
    `$cert = [Security.Cryptography.X509Certificates.X509Certificate2]::new($quotedCertificate)
    if (`$cert.Thumbprint -ne '$thumbprint' -or `$cert.Subject -ne 'CN=FEYORA') { throw 'Certificato modificato.' }
    Import-Certificate -FilePath $quotedCertificate -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
    exit 0
} catch { exit 1 }
"@
        $encodedCommand = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($trustCommand))
        $trusted = Start-Process -FilePath "$PSHOME\powershell.exe" -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList @('-NoProfile', '-EncodedCommand', $encodedCommand)
        if ($trusted.ExitCode -ne 0 -or -not (Test-Path -LiteralPath "Cert:\LocalMachine\TrustedPeople\$thumbprint")) {
            throw 'Certificato non installato. Il consenso amministratore potrebbe essere stato annullato.'
        }
    }
    # Install frameworks independently: -DependencyPath rejects even valid bundled
    # frameworks when the final .NET Native package does not reference them.
    $dependencies = @()
    foreach ($architecture in @('x64', 'neutral')) {
        $folder = Join-Path $PSScriptRoot "Dependencies\$architecture"
        if (Test-Path -LiteralPath $folder) {
            $dependencies += @(Get-ChildItem -LiteralPath $folder -File | Where-Object { $_.Extension -in @('.appx', '.msix') } | ForEach-Object { $_.FullName })
        }
    }
    Write-Host "Pacchetto: $($package.Name)"
    Write-Host "Dipendenze incluse: $($dependencies.Count)"
    $installParameters = @{ Path = $package.FullName; ForceUpdateFromAnyVersion = $true; ForceApplicationShutdown = $true; ErrorAction = 'Stop' }
    foreach ($dependency in $dependencies) {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive = [IO.Compression.ZipFile]::OpenRead($dependency)
        try {
            $reader = [IO.StreamReader]::new($archive.GetEntry('AppxManifest.xml').Open())
            try { [xml]$manifest = $reader.ReadToEnd() } finally { $reader.Dispose() }
        } finally { $archive.Dispose() }
        $identity = $manifest.Package.Identity
        $installed = @(Get-AppxPackage -Name $identity.Name | Where-Object {
            $_.Publisher -eq $identity.Publisher -and
            ([string]$_.Architecture).ToLowerInvariant() -eq ([string]$identity.ProcessorArchitecture).ToLowerInvariant() -and
            [version]$_.Version -ge [version]$identity.Version
        })
        if (-not $installed.Count) { Add-AppxPackage -Path $dependency -ErrorAction Stop }
    }
    try {
        Add-AppxPackage @installParameters
        Write-Host 'Estensione FEYORA installata.' -ForegroundColor Green
    } catch {
        $resultCode = 1
        Write-Warning 'Installazione o aggiornamento del widget non riuscito.'
        Write-Host ($_ | Out-String)
    }
    $legacyHome = @(Get-AppxPackage -Name 'Feyora.FseHome' -ErrorAction SilentlyContinue)
    if ($legacyHome.Count) {
        try {
            $legacyHome | Remove-AppxPackage -ErrorAction Stop
            Write-Host 'Rimossa la vecchia app FEYORA Home per Xbox mode.'
        } catch {
            Write-Warning 'Non sono riuscito a rimuovere la vecchia FEYORA Home.'
            Write-Host ($_ | Out-String)
        }
    }
    Write-Host 'Apri Xbox Game Bar > Widget > FEYORA Control Center.'
}
catch {
    $resultCode = 1
    Write-Host 'Installazione non riuscita:' -ForegroundColor Red
    Write-Host ($_ | Out-String) -ForegroundColor Red
    Write-Host "Dettagli: $logFile"
}
finally {
    if ($transcribing) { Stop-Transcript | Out-Null }
}
exit $resultCode
