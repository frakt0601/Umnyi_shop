# Запуск сайта «Умный Шопинг»: API + статический сервер + браузер
# Запуск: правой кнопкой по файлу → «Выполнить с помощью PowerShell»
#   либо: powershell -ExecutionPolicy Bypass -File start.ps1

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$apiDir = Join-Path $root 'api'
$uvicorn = Join-Path $apiDir '.venv\Scripts\uvicorn.exe'

function Test-Port($port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
}

Write-Host ''
Write-Host 'Умный Шопинг — запуск' -ForegroundColor Cyan
Write-Host ''

if (-not (Test-Path $uvicorn)) {
    Write-Host 'Не найдено окружение api\.venv. Выполни один раз:' -ForegroundColor Yellow
    Write-Host '  py -3.14 -m venv api\.venv'
    Write-Host '  api\.venv\Scripts\pip install -r api\requirements.txt'
    exit 1
}

if (Test-Port 8000) {
    Write-Host 'API уже работает: http://127.0.0.1:8000' -ForegroundColor DarkGray
} else {
    Start-Process -FilePath $uvicorn -ArgumentList 'main:app', '--host', '127.0.0.1', '--port', '8000' `
        -WorkingDirectory $apiDir -WindowStyle Minimized
    Write-Host 'API запускается: http://127.0.0.1:8000' -ForegroundColor Green
}

if (Test-Port 4180) {
    Write-Host 'Сайт уже работает: http://127.0.0.1:4180' -ForegroundColor DarkGray
} else {
    Start-Process -FilePath 'python' -ArgumentList '-m', 'http.server', '4180', '--bind', '127.0.0.1' `
        -WorkingDirectory $root -WindowStyle Minimized
    Write-Host 'Сайт запускается: http://127.0.0.1:4180' -ForegroundColor Green
}

# Браузер с портом отладки: без него парсеры не могут сходить в магазины
$browserScript = Join-Path $root 'browser.ps1'
if (Test-Path $browserScript) {
    Start-Process -FilePath 'powershell' -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $browserScript `
        -WindowStyle Hidden -Wait
    Write-Host 'Браузер для парсеров: порт 9222' -ForegroundColor Green
}

Start-Sleep -Seconds 4
Start-Process 'http://127.0.0.1:4180'

Write-Host ''
Write-Host 'Готово. Окна серверов свёрнуты в панели задач.' -ForegroundColor Cyan
Write-Host 'Остановить всё: powershell -ExecutionPolicy Bypass -File stop.ps1'
Write-Host ''
