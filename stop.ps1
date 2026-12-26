# Остановка серверов «Умный Шопинг»
# Запуск: powershell -ExecutionPolicy Bypass -File stop.ps1

foreach ($port in 8000, 4180) {
    $connection = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($connection) {
        $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
        if ($process) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            Write-Host "порт $port — остановлен ($($process.ProcessName))" -ForegroundColor Yellow
        }
    } else {
        Write-Host "порт $port — уже свободен" -ForegroundColor DarkGray
    }
}
