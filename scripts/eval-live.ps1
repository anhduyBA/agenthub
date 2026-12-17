# Chạy Review & Eval cho 2 agent mẫu với model thật qua gateway tạm.
# Cần chạy .\scripts\dev-gateway.ps1 ở một cửa sổ khác trước.
$root = Split-Path -Parent $PSScriptRoot
function Import-DotEnv($path) {
    if (-not (Test-Path $path)) { return }
    foreach ($line in Get-Content $path -Encoding UTF8) {
        if ($line -match '^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$' -and $Matches[2] -ne '') {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim('"'), "Process")
        }
    }
}
Import-DotEnv (Join-Path $root ".env")
if (-not $env:LITELLM_MASTER_KEY) { Write-Error "Chưa có LITELLM_MASTER_KEY: chạy .\scripts\dev-gateway.ps1 trước."; exit 1 }
$env:AGENTHUB_EVAL_RUN_TOKEN = $env:LITELLM_MASTER_KEY
$env:AGENTHUB_GATEWAY_URL = if ($env:AGENTHUB_GATEWAY_URL) { $env:AGENTHUB_GATEWAY_URL } else { "http://127.0.0.1:4000" }
$py = Join-Path $root ".venv\Scripts\python.exe"
New-Item -ItemType Directory -Force (Join-Path $root "reports") | Out-Null
foreach ($a in "invoice-extractor", "support-reply") {
    & $py -m agenthub_review (Join-Path $root "agents\examples\$a") --workers 2 --out (Join-Path $root "reports\$a.json")
}
