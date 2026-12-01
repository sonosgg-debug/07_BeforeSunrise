#!/bin/bash
# ==============================================================================
# Hyperliquid Semiconductor Pre-Market Report - Oracle Server Execution Script
# Runs Mon~Fri 07:05 KST via Crontab (5 7 * * 1-5)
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

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting hyperliquid_daily.py..." >> hyperliquid_execution.log
$PYTHON_BIN hyperliquid_daily.py >> hyperliquid_execution.log 2>&1
