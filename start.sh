#!/usr/bin/env sh
set -eu

MODE="${APP_RUN_MODE:-once}"
INTERVAL="${WATCH_INTERVAL_SECONDS:-300}"
LOCAL_FOLDER="${INPUT_DIR:-/data/facturasdian/entrada_manual}"

case "$MODE" in
  once)
    exec python -m src.main --once
    ;;
  watch)
    exec python -m src.main --watch --interval "$INTERVAL"
    ;;
  local-folder)
    exec python -m src.main --local-folder "$LOCAL_FOLDER"
    ;;
  rebuild-db-from-csv)
    exec python -m src.main --rebuild-db-from-csv
    ;;
  *)
    echo "APP_RUN_MODE invalido: $MODE"
    echo "Valores permitidos: once, watch, local-folder, rebuild-db-from-csv"
    exit 1
    ;;
esac
