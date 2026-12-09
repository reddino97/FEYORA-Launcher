$ErrorActionPreference = 'Stop'
$project = Join-Path $PSScriptRoot '..\performance_sensors\Feyora.PerformanceSensors.csproj'
$output = Join-Path $PSScriptRoot '..\dist\FEYORA\components\PerformanceSensors'
$project = [System.IO.Path]::GetFullPath($project)
$output = [System.IO.Path]::GetFullPath($output)
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Write-Error 'Per compilare i sensori serve il .NET SDK. Installare il SDK o usare una build con PerformanceSensors gia compilato.'
}
New-Item -ItemType Directory -Force -Path $output | Out-Null
dotnet publish $project --configuration Release --output $output
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (-not (Test-Path (Join-Path $output 'Feyora.PerformanceSensors.exe'))) {
    throw 'Il bridge LibreHardwareMonitor non e stato prodotto.'
}
$license = Join-Path $output 'LibreHardwareMonitor-LICENSE.txt'
if (-not (Test-Path $license)) {
    $licenseUrl = 'https://raw.githubusercontent.com/LibreHardwareMonitor/LibreHardwareMonitor/3d331e3370efb858411f19511373eff65a218701/LICENSE'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $licenseUrl -OutFile $license
}
