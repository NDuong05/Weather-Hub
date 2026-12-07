<#
.SYNOPSIS
    Chuyển cấu hình Weather Hub giữa Local và Production bằng 1 lệnh.
.EXAMPLE
    .\scripts\switch_env.ps1 -Mode local
    .\scripts\switch_env.ps1 -Mode local -Apply
    .\scripts\switch_env.ps1 -Mode prod -Domain https://weatherhub.vn
    .\scripts\switch_env.ps1 -Mode prod -Domain https://weatherhub.vn -AdminUrl https://admin.weatherhub.vn -Apply
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("local", "prod")]
    [string]$Mode,

    [string]$Domain = "",
    [string]$AdminUrl = "",
    [switch]$Apply
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $repoRoot ".env"
$examplePath = Join-Path $repoRoot ".env.example"

if (-not (Test-Path $envPath)) {
    if (-not (Test-Path $examplePath)) {
        throw "Không tìm thấy .env hoặc .env.example tại $repoRoot"
    }
    Copy-Item $examplePath $envPath
    Write-Host "[+] Đã tạo .env mới từ .env.example" -ForegroundColor Cyan
}

if ($Mode -eq "local") {
    $appUrl = if ($Domain.Trim()) { $Domain.Trim().TrimEnd("/") } else { "http://localhost:8501" }
    $resolvedAdminUrl = if ($AdminUrl.Trim()) { $AdminUrl.Trim().TrimEnd("/") } else { "http://localhost:8502" }
} else {
    $cleanDomain = $Domain.Trim().TrimEnd("/")
    if (-not $cleanDomain) {
        throw "Chế độ prod yêu cầu truyền -Domain (ví dụ: -Domain https://weatherhub.vn)"
    }
    if ($cleanDomain -notmatch '^https://[A-Za-z0-9.-]+(:\d+)?$') {
        throw "Domain production phải bắt đầu bằng https:// và không chứa đường dẫn thừa (ví dụ: https://weatherhub.vn)"
    }
    $appUrl = $cleanDomain
    if ($AdminUrl.Trim()) {
        $resolvedAdminUrl = $AdminUrl.Trim().TrimEnd("/")
        if ($resolvedAdminUrl -notmatch '^https://') {
            throw "AdminUrl ở chế độ prod phải bắt đầu bằng https://"
        }
    } else {
        $uri = [System.Uri]$appUrl
        $adminHost = if ($uri.Host.StartsWith("www.")) { "admin." + $uri.Host.Substring(4) } else { "admin." + $uri.Host }
        $portSuffix = if (-not $uri.IsDefaultPort) { ":$($uri.Port)" } else { "" }
        $resolvedAdminUrl = "https://$adminHost$portSuffix"
    }
}

function Set-EnvValue {
    param(
        [System.Collections.Generic.List[string]]$Lines,
        [string]$Key,
        [string]$Value
    )
    $pattern = "^\s*$([regex]::Escape($Key))="
    $matched = $false
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i] -match $pattern) {
            if (-not $matched) {
                $Lines[$i] = "$Key=$Value"
                $matched = $true
            } else {
                # Xóa các khóa trùng lặp nếu có
                $Lines.RemoveAt($i)
                $i--
            }
        }
    }
    if (-not $matched) {
        $Lines.Add("$Key=$Value")
    }
}

$rawLines = [System.Collections.Generic.List[string]]::new()
foreach ($line in (Get-Content -Path $envPath -Encoding UTF8)) {
    $rawLines.Add($line)
}

Set-EnvValue -Lines $rawLines -Key "PUBLIC_APP_URL" -Value $appUrl
Set-EnvValue -Lines $rawLines -Key "MAIN_APP_URL" -Value $appUrl
Set-EnvValue -Lines $rawLines -Key "ADMIN_BASE_URL" -Value $resolvedAdminUrl
Set-EnvValue -Lines $rawLines -Key "GOOGLE_APP_URL" -Value $appUrl
# Để trống để backend tự suy ra {PUBLIC_APP_URL}/api/v1/auth/google/callback
Set-EnvValue -Lines $rawLines -Key "GOOGLE_REDIRECT_URI" -Value ""

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($envPath, ($rawLines -join "`r`n") + "`r`n", $utf8NoBom)

# Kiểm tra tình trạng Google credentials (không in giá trị bí mật)
$hasClientId = $false
$hasClientSecret = $false
foreach ($line in $rawLines) {
    if ($line -match '^\s*GOOGLE_CLIENT_ID=(.+)$' -and $Matches[1].Trim()) { $hasClientId = $true }
    if ($line -match '^\s*GOOGLE_CLIENT_SECRET=(.+)$' -and $Matches[1].Trim()) { $hasClientSecret = $true }
}

$callbackUri = "$appUrl/api/v1/auth/google/callback"

Write-Host ""
Write-Host "=== Đã chuyển cấu hình .env sang chế độ: $($Mode.ToUpper()) ===" -ForegroundColor Green
Write-Host "  PUBLIC_APP_URL      : $appUrl"
Write-Host "  ADMIN_BASE_URL      : $resolvedAdminUrl"
Write-Host "  GOOGLE_REDIRECT_URI : (tự động) $callbackUri"
Write-Host ""
Write-Host "Google Cloud Console (copy & dán vào OAuth 2.0 Web Client):" -ForegroundColor Cyan
Write-Host "  Authorized JavaScript origin : $appUrl"
Write-Host "  Authorized redirect URI      : $callbackUri"

if (-not $hasClientId -or -not $hasClientSecret) {
    Write-Host ""
    Write-Host "[!] Lưu ý: GOOGLE_CLIENT_ID hoặc GOOGLE_CLIENT_SECRET trong .env đang trống. Hãy điền vào để bật đăng nhập Google." -ForegroundColor Yellow
}

Push-Location $repoRoot
try {
    docker compose config --quiet
    if ($LASTEXITCODE -ne 0) {
        throw "Kiểm tra docker compose config thất bại."
    }
    Write-Host ""
    Write-Host "[OK] docker compose config hợp lệ." -ForegroundColor Green

    if ($Apply) {
        Write-Host "[...] Đang rebuild & khởi động lại api, app, admin..." -ForegroundColor Cyan
        docker compose up -d --build --no-deps api app admin
        if ($LASTEXITCODE -ne 0) {
            throw "docker compose up thất bại."
        }
        Write-Host "[OK] Đã áp dụng cấu hình mới thành công!" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "Chạy lệnh sau để áp dụng lên Docker (hoặc thêm cờ -Apply ở lần sau):" -ForegroundColor Yellow
        Write-Host "  docker compose up -d --build --no-deps api app admin"
    }
} finally {
    Pop-Location
}
