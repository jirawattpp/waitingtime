$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .env.local)) {
    $secrets = @([guid]::NewGuid().ToString('N').Substring(0,16),[guid]::NewGuid().ToString('N'))
    Set-Content -Path .env.local -Value $secrets -Encoding ASCII
}
$keys=Get-Content .env.local
$env:ADMIN_PASSWORD=$keys[0]
$env:CONFIG_KEY=$keys[1]
$env:DB_PASSWORD=''
$env:LOCAL_DB='local-xe4.db'
$env:ALLOW_LIVE='no'
$env:DATA_MODE='xe4'
$env:SECURE_COOKIE='no'
$env:DEV_PREFILL_PASSWORD='yes'
$env:HOSP_CODE='11256'
$env:WEB_DIR=if(Test-Path .local-web/index.html){'.local-web'}else{'dist'}
Write-Host "Admin http://127.0.0.1:8186/admin password $env:ADMIN_PASSWORD"
Start-Process -WindowStyle Hidden -FilePath .venv/Scripts/python.exe -ArgumentList '-m','uvicorn','main:app','--host','127.0.0.1','--port','8186','--no-access-log'
