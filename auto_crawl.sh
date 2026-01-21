#!/bin/bash
# Automated crawl script with health check and error handling
# Usage: ./auto_crawl.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="$LOG_DIR/auto_crawl_$TIMESTAMP.log"

echo "Starting automated crawl at $(date)" | tee -a "$LOG_FILE"

# Activate virtual environment
if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
else
    echo "ERROR: Virtual environment not found" | tee -a "$LOG_FILE"
    exit 1
fi

# Health check
echo "Running health check..." | tee -a "$LOG_FILE"
if python ken_playwright_crawler.py healthcheck 2>&1 | tee -a "$LOG_FILE"; then
    echo "Health check passed" | tee -a "$LOG_FILE"
else
    echo "ERROR: Health check failed - aborting crawl" | tee -a "$LOG_FILE"
    exit 1
fi

# Run crawl with resume
echo "Starting crawl..." | tee -a "$LOG_FILE"
python ken_playwright_crawler.py crawl --articles-only --resume 2>&1 | tee -a "$LOG_FILE"

EXIT_CODE=$?

if [ $EXIT_CODE -eq 0 ]; then
    echo "Crawl completed successfully at $(date)" | tee -a "$LOG_FILE"
else
    echo "ERROR: Crawl failed with exit code $EXIT_CODE at $(date)" | tee -a "$LOG_FILE"
    exit $EXIT_CODE
fi

# Optional: Clean up old logs (keep last 30 days)
find "$LOG_DIR" -name "auto_crawl_*.log" -mtime +30 -delete

echo "Done" | tee -a "$LOG_FILE"
