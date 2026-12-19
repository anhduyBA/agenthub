# Chạy gateway tạm (LiteLLM) trên http://127.0.0.1:4000, chỉ nghe trên máy này.
# Dùng: .\scripts\dev-gateway.ps1        (đọc key model từ file .env ở gốc repo)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
function Import-DotEnv($path) {
    if (-not (Test-Path $path)) { return }
    foreach ($line in Get-Content $path -Encoding UTF8) {
        if ($line -match '^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$' -and $Matches[2] -ne '') {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim('"'), "Process")
        }
    }
}
$envFile = Join-Path $root ".env"
Import-DotEnv $envFile
if (-not $env:ANTHROPIC_API_KEY -and -not $env:GEMINI_API_KEY) {
    Write-Error "Chưa có key model. Sao chép .env.example thành .env rồi điền GEMINI_API_KEY hoặc ANTHROPIC_API_KEY."
}
if (-not $env:LITELLM_MASTER_KEY) {
    # Khoá truy cập gateway, sinh ngẫu nhiên một lần và lưu vào .env (đã gitignore).
    # Agent gửi khoá này trong header Authorization như token của lượt chạy.
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $env:LITELLM_MASTER_KEY = "sk-dev-" + (($bytes | ForEach-Object { $_.ToString("x2") }) -join "")
    Add-Content -Path $envFile -Value "LITELLM_MASTER_KEY=$($env:LITELLM_MASTER_KEY)" -Encoding UTF8
    Write-Host "Đã sinh LITELLM_MASTER_KEY và lưu vào .env"
}
$py = Join-Path $root ".venv-gateway\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "Cài LiteLLM lần đầu..."
    py -3.12 -m venv (Join-Path $root ".venv-gateway")
    # litellm 1.114 lỗi khi khởi động nếu thiếu a2a-sdk, nên cài kèm và khoá phiên bản
    & $py -m pip install -q "litellm[proxy]==1.114.0" "a2a-sdk==1.4.1"
}
$litellm = Join-Path $root ".venv-gateway\Scripts\litellm.exe"
& $litellm --config (Join-Path $root "infra\dev-gateway\litellm.yaml") --host 127.0.0.1 --port 4000
