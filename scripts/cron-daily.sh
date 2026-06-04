#!/usr/bin/env bash
# Daily cron wrapper for hexu.
# Install in user crontab, e.g.:
#   30 6 * * * /Users/you/path/to/hexu/scripts/cron-daily.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p output/logs
uv run hexu brief 2>&1 | tee -a "output/logs/$(date +%Y%m%d).log"
