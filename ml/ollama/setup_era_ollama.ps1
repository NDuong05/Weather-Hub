param(
    [string]$GgufPath = (Join-Path $PSScriptRoot 'era-vn-3b-Q4_K_M.gguf'),
    [string]$ModelName = 'weatherhub-era',
    [string]$ApiBase = 'http://127.0.0.1:8000'
)

$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
    Write-Host 'Chưa cài Ollama. Chạy lệnh chính xác sau:'
    Write-Host 'winget install Ollama.Ollama'
    exit 1
}
if (-not (Test-Path -LiteralPath $GgufPath -PathType Leaf)) {
    Write-Host "Không tìm thấy GGUF: $GgufPath"
    Write-Host 'Hãy tải era-vn-3b-Q4_K_M.gguf từ Kaggle/Colab và đặt vào thư mục ml/ollama (cùng thư mục với script), hoặc truyền -GgufPath tới tệp đã tải.'
    exit 1
}

$modelfile = Join-Path $PSScriptRoot 'Modelfile'
Push-Location $PSScriptRoot
try {
    & ollama create $ModelName -f $modelfile
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host 'Smoke test ERA bằng tiếng Việt:'
    & ollama run $ModelName 'Phân tích ngắn gọn: nhiệt độ hôm nay 31°C, độ phủ dữ liệu 98%. Nêu một nhận xét.'
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Đã tạo $ModelName. Kiểm tra API: GET $ApiBase/api/v1/era/status"
    Write-Host 'Kỳ vọng: mode: hybrid (ERA ML Core -> ERA-3B cục bộ khi phù hợp).'
} finally { Pop-Location }
