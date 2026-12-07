#!/usr/bin/env bash
# Chuyển cấu hình Weather Hub giữa Local và Production bằng 1 lệnh.
# Ví dụ:
#   ./scripts/switch_env.sh local
#   ./scripts/switch_env.sh local --apply
#   ./scripts/switch_env.sh prod https://weatherhub.vn
#   ./scripts/switch_env.sh prod https://weatherhub.vn --admin-url https://admin.weatherhub.vn --apply

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_ROOT/.env"
EXAMPLE_FILE="$REPO_ROOT/.env.example"

MODE="${1:-}"
shift || true

DOMAIN=""
ADMIN_URL=""
APPLY=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply)
      APPLY=1
      shift
      ;;
    --admin-url)
      ADMIN_URL="${2:-}"
      shift 2
      ;;
    -*)
      echo "Tham số không hợp lệ: $1" >&2
      exit 1
      ;;
    *)
      if [[ -z "$DOMAIN" ]]; then
        DOMAIN="$1"
      fi
      shift
      ;;
  esac
done

if [[ "$MODE" != "local" && "$MODE" != "prod" ]]; then
  echo "Cách dùng:" >&2
  echo "  $0 local [--apply]" >&2
  echo "  $0 prod https://tenmien.com [--admin-url https://admin.tenmien.com] [--apply]" >&2
  exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
  cp "$EXAMPLE_FILE" "$ENV_FILE"
  echo "[+] Đã tạo .env mới từ .env.example"
fi

DOMAIN="${DOMAIN%/}"
ADMIN_URL="${ADMIN_URL%/}"

if [[ "$MODE" == "local" ]]; then
  APP_URL="${DOMAIN:-http://localhost:8501}"
  RESOLVED_ADMIN_URL="${ADMIN_URL:-http://localhost:8502}"
else
  if [[ -z "$DOMAIN" ]]; then
    echo "Chế độ prod yêu cầu truyền domain (vd: https://weatherhub.vn)" >&2
    exit 1
  fi
  if [[ ! "$DOMAIN" =~ ^https://[A-Za-z0-9.-]+(:[0-9]+)?$ ]]; then
    echo "Domain production phải bắt đầu bằng https:// và không có path thừa." >&2
    exit 1
  fi
  APP_URL="$DOMAIN"
  if [[ -n "$ADMIN_URL" ]]; then
    if [[ ! "$ADMIN_URL" =~ ^https:// ]]; then
      echo "--admin-url ở chế độ prod phải bắt đầu bằng https://" >&2
      exit 1
    fi
    RESOLVED_ADMIN_URL="$ADMIN_URL"
  else
    HOST_PORT="${APP_URL#https://}"
    HOST_NO_WWW="${HOST_PORT#www.}"
    RESOLVED_ADMIN_URL="https://admin.${HOST_NO_WWW}"
  fi
fi

upsert_env() {
  local key="$1"
  local val="$2"
  local tmp
  tmp="$(mktemp)"
  awk -v k="$key" -v v="$val" '
    BEGIN { found = 0 }
    $0 ~ "^[[:space:]]*" k "=" {
      if (!found) { print k "=" v; found = 1 }
      next
    }
    { print }
    END { if (!found) print k "=" v }
  ' "$ENV_FILE" > "$tmp"
  mv "$tmp" "$ENV_FILE"
}

upsert_env "PUBLIC_APP_URL" "$APP_URL"
upsert_env "MAIN_APP_URL" "$APP_URL"
upsert_env "ADMIN_BASE_URL" "$RESOLVED_ADMIN_URL"
upsert_env "GOOGLE_APP_URL" "$APP_URL"
upsert_env "GOOGLE_REDIRECT_URI" ""

CALLBACK_URI="${APP_URL}/api/v1/auth/google/callback"

echo ""
echo "=== Đã chuyển cấu hình .env sang chế độ: ${MODE^^} ==="
echo "  PUBLIC_APP_URL      : $APP_URL"
echo "  ADMIN_BASE_URL      : $RESOLVED_ADMIN_URL"
echo "  GOOGLE_REDIRECT_URI : (tự động) $CALLBACK_URI"
echo ""
echo "Google Cloud Console (copy & dán vào OAuth 2.0 Web Client):"
echo "  Authorized JavaScript origin : $APP_URL"
echo "  Authorized redirect URI      : $CALLBACK_URI"

if ! grep -Eq '^[[:space:]]*GOOGLE_CLIENT_ID=[^[:space:]]+' "$ENV_FILE" || \
   ! grep -Eq '^[[:space:]]*GOOGLE_CLIENT_SECRET=[^[:space:]]+' "$ENV_FILE"; then
  echo ""
  echo "[!] Lưu ý: GOOGLE_CLIENT_ID hoặc GOOGLE_CLIENT_SECRET trong .env đang trống."
fi

cd "$REPO_ROOT"
docker compose config --quiet
echo ""
echo "[OK] docker compose config hợp lệ."

if [[ "$APPLY" -eq 1 ]]; then
  echo "[...] Đang rebuild & khởi động lại api, app, admin..."
  docker compose up -d --build --no-deps api app admin
  echo "[OK] Đã áp dụng cấu hình mới thành công!"
else
  echo ""
  echo "Chạy lệnh sau để áp dụng lên Docker (hoặc thêm cờ --apply):"
  echo "  docker compose up -d --build --no-deps api app admin"
fi
