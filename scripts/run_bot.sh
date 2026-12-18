#!/usr/bin/env sh
set -eu
if [ -z "${BOT_TOKEN:-}" ]; then
  echo "BOT_TOKEN is unset; bot is intentionally idle while API/admin services remain available. Set token and recreate the bot service."
  exec sleep infinity
fi
exec python -m app.main
