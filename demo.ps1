$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .venv/Scripts/python.exe)) {
    uv venv --python 3.12
    if ($LASTEXITCODE) { throw 'Python setup failed' }
    uv pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Dependency installation failed' }
}
if (!(Test-Path dist/index.html)) {
    npm.cmd ci --ignore-scripts
    if ($LASTEXITCODE) { throw 'npm ci failed' }
    npm.cmd run build
    if ($LASTEXITCODE) { throw 'Build failed' }
}
$env:DATA_MODE='demo'
$env:DB_PASSWORD=''
$env:LOCAL_DB='local-demo.db'
$env:ALLOW_LIVE='no'
$env:SECURE_COOKIE='no'
$env:DEV_PREFILL_PASSWORD='yes'
$env:ADMIN_PASSWORD=[guid]::NewGuid().ToString('N').Substring(0,16)
Write-Host 'Dashboard http://127.0.0.1:8185'
Write-Host "Temporary admin password $env:ADMIN_PASSWORD"
.venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8185 --no-access-log
