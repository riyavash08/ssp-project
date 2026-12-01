$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path '.venv\Scripts\python.exe')) {
    if ($env:GITHUB_ACTIONS) {
        python -m venv .venv
    } else {
        py -3.11 -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 is required to create the virtual environment.' }
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $python -c "import sys; assert sys.version_info[:2] == (3, 11), 'Use a Python 3.11 virtual environment'"
if ($LASTEXITCODE -ne 0) { throw 'This project requires a Python 3.11 virtual environment.' }

& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Package installation failed.' }
& $python -m PyInstaller --noconfirm --clean --onedir --console `
    --name CISDockerComparison `
    --collect-submodules transformers.models.auto `
    --collect-submodules transformers.models.gemma3 `
    --collect-submodules transformers.generation `
    --collect-submodules transformers.integrations `
    --collect-data transformers `
    --collect-data huggingface_hub `
    --copy-metadata transformers `
    --copy-metadata torch `
    --copy-metadata tokenizers `
    --copy-metadata accelerate `
    --copy-metadata safetensors `
    --copy-metadata huggingface-hub `
    --copy-metadata pypdf `
    --copy-metadata PyYAML `
    run_project.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
$exe = Join-Path $PSScriptRoot 'dist\CISDockerComparison\CISDockerComparison.exe'
if (-not (Test-Path $exe)) { throw "Expected executable missing: $exe" }
& $exe --help
if ($LASTEXITCODE -ne 0) { throw 'Executable failed the --help smoke test.' }
Write-Host "Built successfully: $exe"
