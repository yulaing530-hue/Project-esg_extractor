# 本機一鍵啟動純 Python Web SPA (:3000) + REST API (:8000)
# 用法：.\run_web.ps1

$api = Start-Process -FilePath "python" -ArgumentList "api_server.py" -PassThru -NoNewWindow
Write-Host "已啟動 REST API: http://127.0.0.1:8000/api/health (PID=$($api.Id))"
Write-Host "正在啟動 Web SPA: http://127.0.0.1:3000/ (按 Ctrl+C 停止)"

try {
    python web_server.py
} finally {
    Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue
}
