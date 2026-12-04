$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "Install uv first using UV_Local_Setup_Guide.txt; then reopen the terminal."
}
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    uv venv --python 3.13 .venv
    if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
}
uv pip install --python .venv\Scripts\python.exe -r requirements.txt --link-mode=copy
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
if (-not (Test-Path ".env")) { Copy-Item .env.example .env }
& .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
if ($LASTEXITCODE -ne 0) { throw "Streamlit launch failed." }
