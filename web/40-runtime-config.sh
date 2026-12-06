#!/bin/sh
set -eu
# Only public deployment settings are emitted; allow a bounded URL alphabet
# that cannot escape the JavaScript string.
SURFACE=${WEB_SURFACE:-user}
USER_URL=${MAIN_APP_URL:-http://localhost:8501}
ADMIN_URL=${ADMIN_BASE_URL:-http://localhost:8502}
case "$SURFACE" in user|admin) ;; *) echo 'Invalid WEB_SURFACE' >&2; exit 1;; esac
for value in "$USER_URL" "$ADMIN_URL"; do
  case "$value" in http://*|https://*) ;; *) echo 'Frontend URL must use http or https' >&2; exit 1;; esac
  case "$value" in *[!a-zA-Z0-9:/._~%?=\&+-]*) echo 'Unsupported character in frontend URL' >&2; exit 1;; esac
done
printf 'window.WEATHERHUB_CONFIG = {surface:"%s",userUrl:"%s",adminUrl:"%s"};\n' "$SURFACE" "$USER_URL" "$ADMIN_URL" > /usr/share/nginx/html/config.js
