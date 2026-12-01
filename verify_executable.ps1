param(
    [string]$ExePath = '',
    [string]$DockerfilesPath = '',
    [string]$HadolintPath = '',
    [int]$MaxFiles = 10
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

if (-not $ExePath) {
    $ExePath = Join-Path $root 'dist\CISDockerComparison\CISDockerComparison.exe'
}
if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    throw "Windows executable not found: $ExePath. Extract the Actions artifact to dist\CISDockerComparison or pass -ExePath."
}
$ExePath = (Resolve-Path -LiteralPath $ExePath).Path

if (-not $HadolintPath) {
    $HadolintPath = Join-Path $root 'hadolint.exe'
}
if (-not (Test-Path -LiteralPath $HadolintPath -PathType Leaf)) {
    Write-Host 'Downloading Hadolint 2.15.1 for the executable test...'
    Invoke-WebRequest -Uri 'https://github.com/hadolint/hadolint/releases/download/v2.15.1/hadolint-windows-x86_64.exe' -OutFile $HadolintPath
}
$HadolintPath = (Resolve-Path -LiteralPath $HadolintPath).Path

if (-not $DockerfilesPath) {
    $downloadArchive = Join-Path $env:USERPROFILE 'Downloads\dockerfiles.zip'
    if (Test-Path -LiteralPath $downloadArchive -PathType Leaf) {
        $DockerfilesPath = $downloadArchive
    } else {
        $sampleDir = Join-Path $env:TEMP 'ssp-windows-executable-sample'
        New-Item -ItemType Directory -Force -Path $sampleDir | Out-Null
        $DockerfilesPath = Join-Path $sampleDir 'Dockerfile'
        "FROM alpine:3.20`nRUN echo hello`n" | Set-Content -Path $DockerfilesPath -Encoding ascii
        $MaxFiles = 1
        Write-Host 'No dockerfiles.zip found; using a generated Dockerfile for the executable check.'
    }
}
if (-not (Test-Path -LiteralPath $DockerfilesPath)) {
    throw "Dockerfile source not found: $DockerfilesPath"
}
$DockerfilesPath = (Resolve-Path -LiteralPath $DockerfilesPath).Path

Write-Host 'Checking executable help...'
& $ExePath --help
if ($LASTEXITCODE -ne 0) { throw 'Executable --help failed.' }

$pairs = @(
    @('v0', 'v1'),
    @('v0', 'v2'),
    @('v1', 'v2'),
    @('v1', 'v1'),
    @('v2', 'v2')
)
foreach ($pair in $pairs) {
    $first = $pair[0]
    $second = $pair[1]
    $pdfA = Join-Path $root "inputs\docker-cis-$first.pdf"
    $pdfB = Join-Path $root "inputs\docker-cis-$second.pdf"
    $yamlA = Join-Path $root "outputs\docker-cis-$first-kdes.yaml"
    $yamlB = Join-Path $root "outputs\docker-cis-$second-kdes.yaml"
    if (-not (Test-Path -LiteralPath $yamlA) -or -not (Test-Path -LiteralPath $yamlB)) {
        throw "Missing YAML inputs for $first vs $second"
    }
    $outputDir = Join-Path $root "outputs\runs\executable-$first-vs-$second"
    Write-Host "Checking executable: $first vs $second"
    & $ExePath $pdfA $pdfB --dockerfiles $DockerfilesPath --hadolint $HadolintPath --max-files $MaxFiles --output-dir $outputDir --reuse-yaml $yamlA $yamlB
    if ($LASTEXITCODE -ne 0) { throw "Executable failed on $first vs $second (exit $LASTEXITCODE)" }
    $result = Join-Path $outputDir 'hadolint_results.csv'
    if (-not (Test-Path -LiteralPath $result -PathType Leaf)) {
        throw "Missing Hadolint result CSV for $first vs $second"
    }
    $header = Get-Content -LiteralPath $result -TotalCount 1
    if ($header -ne 'FilePath,DefaultSeverity,RULEID,COUNT') {
        throw "Incorrect CSV header for $first vs $second : $header"
    }
}
Write-Host 'SUCCESS: Packaged Windows executable completed all five benchmark comparisons.'
