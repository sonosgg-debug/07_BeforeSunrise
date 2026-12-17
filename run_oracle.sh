#!/bin/bash
# ==============================================================================
# BeforeSunrise - Oracle Linux Server Execution Script
# ==============================================================================

# Change to script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

# Determine Python executable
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

# Runs year-round at 06:05 KST (Tue-Sat) so both US regular market close (05:00 EDT / 06:00 EST)
# and KRX KOSPI200 Night Futures final close (06:00 KST year-round) are 100% finalized.
$PYTHON_BIN daily_indicators.py >> execution.log 2>&1
$PYTHON_BIN ai_semi_performance.py >> execution.log 2>&1
