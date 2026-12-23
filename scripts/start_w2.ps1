# 準備或啟動獨立 W2 Docker 環境，設定由本機 .env 提供。
param([switch]$Prepare)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    if (-not (Test-Path -LiteralPath .env)) {
        $pgSecret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
        $jwtSecret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(48)).ToLowerInvariant()
        $settings = Get-Content -Raw -Encoding utf8 .env.example
        $settings.Replace('POSTGRES_USER=freshchef_app','POSTGRES_USER=freshchef_w2').
            Replace('POSTGRES_DB=freshchef','POSTGRES_DB=freshchef_w2').
            Replace('POSTGRES_PASSWORD=replace_me',"POSTGRES_PASSWORD=$pgSecret").
            Replace('JWT_SECRET_KEY=',"JWT_SECRET_KEY=$jwtSecret").
            Replace('POSTGRES_PORT=5433','POSTGRES_PORT=15482').
            Replace('DOCKER_API_PORT=8000','DOCKER_API_PORT=18180').
            Replace('DOCKER_WEB_PORT=5173','DOCKER_WEB_PORT=18181').
            Replace('AVATAR_PUBLIC_BASE_URL=http://127.0.0.1:8000','AVATAR_PUBLIC_BASE_URL=http://127.0.0.1:18181') |
            Set-Content -NoNewline -Encoding utf8NoBOM .env
    }
    New-Item -Force -ItemType Directory instance/avatars | Out-Null
    if ($Prepare) {
        Write-Output '已備妥 .env。要啟用食材辨識時，請在本機填入 GEMINI_API_KEY。'
        return
    }
    $files = @('-p','freshchef-w2','-f','compose.yaml','-f','compose.full.yaml','-f','compose.w2.yaml')
    docker compose @files --env-file .env up -d --build --wait
    if ($LASTEXITCODE) { throw 'FreshChef W2 啟動失敗，請檢查 Docker Desktop 與 Compose 紀錄。' }
    docker compose @files --env-file .env exec -T api python scripts/seed.py
    if ($LASTEXITCODE) { throw 'W2 主檔初始化失敗。' }
    Write-Output 'FreshChef W2 前台 http://127.0.0.1:18181/'
}
finally {
    Pop-Location
}
