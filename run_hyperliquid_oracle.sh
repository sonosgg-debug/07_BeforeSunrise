#!/bin/bash
# ==============================================================================
# Hyperliquid Semiconductor Pre-Market / Evening Report - Oracle Server Script
# Runs via Crontab:
#   - Morning: Mon~Fri 07:05 KST (5 7 * * 1-5)
#   - Evening: Mon~Fri 19:00 KST (0 19 * * 1-5 --cron --mode evening)
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

if [ -f "/home/ubuntu/venv_apps/bin/python3" ]; then
    PYTHON_BIN="/home/ubuntu/venv_apps/bin/python3"
elif [ -d "venv" ]; then
    source venv/bin/activate
    PYTHON_BIN="python3"
elif [ -d ".venv" ]; then
    source .venv/bin/activate
    PYTHON_BIN="python3"
else
    PYTHON_BIN="python3"
fi

# Collect CLI args for hyperliquid_daily.py (strip --cron)
IS_CRON=0
IS_EVENING=0
PY_ARGS=()
for arg in "$@"; do
    if [ "$arg" = "--cron" ]; then
        IS_CRON=1
    else
        PY_ARGS+=("$arg")
        if [ "$arg" = "evening" ]; then
            IS_EVENING=1
        fi
    fi
done

# When triggered right at 19:00:00 by cron, pause 15s so the 18:59~19:00 candle settles cleanly
if [ "$IS_CRON" -eq 1 ] && [ "$IS_EVENING" -eq 1 ]; then
    sleep 15
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting hyperliquid_daily.py ${PY_ARGS[*]}..." >> hyperliquid_execution.log
$PYTHON_BIN hyperliquid_daily.py "${PY_ARGS[@]}" >> hyperliquid_execution.log 2>&1
