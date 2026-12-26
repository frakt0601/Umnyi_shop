# Запуск браузера для парсеров в режиме отладки (порт 9222)
# Парсеры подключаются к такому браузеру и работают в нём же.

$profile = Join-Path $env:LOCALAPPDATA 'SmartShoppingChrome'
$port = 9222

function Test-Cdp {
    try {
        $response = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$port/json/version" -TimeoutSec 2
        return $response.StatusCode -eq 200
    } catch {
        return $false
    }
}

Write-Host ''
Write-Host 'Умный Шопинг — браузер для парсеров' -ForegroundColor Cyan

if (Test-Cdp) {
    Write-Host "Порт $port уже открыт — парсеры подключатся к нему." -ForegroundColor DarkGray
    exit 0
}

$candidates = @(
    'C:\Program Files\Google\Chrome\Application\chrome.exe',
    'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
    (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe'),
    'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    'C:\Program Files\Microsoft\Edge\Application\msedge.exe'
)
$browser = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $browser) {
    Write-Host 'Не найден ни Chrome, ни Edge.' -ForegroundColor Red
    Write-Host 'Установи Chrome: winget install Google.Chrome'
    exit 1
}

Write-Host "Браузер: $browser"
Write-Host "Профиль: $profile"

Start-Process -FilePath $browser -ArgumentList @(
    "--remote-debugging-port=$port",
    "--user-data-dir=$profile",
    '--no-first-run',
    '--no-default-browser-check',
    '--window-size=1366,768',
    '--no-proxy-server'
) -WindowStyle Minimized

for ($i = 1; $i -le 15; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Cdp) {
        Write-Host "Порт $port открылся через $i сек." -ForegroundColor Green
        Write-Host 'Теперь можно запускать парсеры.'
        exit 0
    }
}

Write-Host "Браузер не открыл порт $port за 15 секунд." -ForegroundColor Yellow
Write-Host 'Возможно, уже запущен другой Chrome с этим профилем — закрой все окна и повтори.'
exit 1
