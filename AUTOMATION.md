# Automation Guide

This guide covers different ways to automate The Ken crawler for hands-free operation.

## Method 1: Python Scheduler (Recommended)

The built-in Python scheduler is the easiest way to run automated crawls.

### Basic Usage

```bash
# Run scheduler in foreground (24-hour interval by default)
python scheduler.py

# Custom interval (every 12 hours)
python scheduler.py --interval 12

# Test run (run once and exit)
python scheduler.py --once
```

### Run as Background Process

**Using nohup (macOS/Linux):**
```bash
nohup python scheduler.py > scheduler_output.log 2>&1 &
```

**Check if running:**
```bash
ps aux | grep scheduler.py
```

**Stop the scheduler:**
```bash
pkill -f scheduler.py
```

### Features

- ✅ Automatic health checks before each crawl
- ✅ Tracks success/failure statistics
- ✅ Stops after 3 consecutive failures
- ✅ Resumes from last successful crawl
- ✅ Logs to `scheduler.log`
- ✅ State saved in `scheduler_state.json`

## Method 2: Cron Jobs

For scheduled runs at specific times.

### Setup Cron

```bash
# Edit crontab
crontab -e

# Add one of these lines:
```

**Daily at 2 AM:**
```cron
0 2 * * * cd /Users/aniket/Desktop/The\ Ken && ./venv/bin/python ken_playwright_crawler.py crawl --articles-only --resume >> logs/cron.log 2>&1
```

**Every 12 hours:**
```cron
0 */12 * * * cd /Users/aniket/Desktop/The\ Ken && ./venv/bin/python ken_playwright_crawler.py crawl --articles-only --resume >> logs/cron.log 2>&1
```

**Weekly on Sundays at 3 AM:**
```cron
0 3 * * 0 cd /Users/aniket/Desktop/The\ Ken && ./venv/bin/python ken_playwright_crawler.py crawl --articles-only --resume >> logs/cron.log 2>&1
```

### With Shell Script

Use the included `auto_crawl.sh` which includes health checks:

```cron
0 2 * * * /Users/aniket/Desktop/The\ Ken/auto_crawl.sh
```

## Method 3: macOS launchd

More reliable than cron on macOS.

### Create Launch Agent

Create file: `~/Library/LaunchAgents/com.theken.crawler.plist`

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.theken.crawler</string>
    
    <key>ProgramArguments</key>
    <array>
        <string>/Users/aniket/Desktop/The Ken/venv/bin/python</string>
        <string>/Users/aniket/Desktop/The Ken/ken_playwright_crawler.py</string>
        <string>crawl</string>
        <string>--articles-only</string>
        <string>--resume</string>
    </array>
    
    <key>WorkingDirectory</key>
    <string>/Users/aniket/Desktop/The Ken</string>
    
    <key>StartInterval</key>
    <integer>86400</integer>  <!-- 24 hours in seconds -->
    
    <key>StandardOutPath</key>
    <string>/Users/aniket/Desktop/The Ken/logs/launchd.log</string>
    
    <key>StandardErrorPath</key>
    <string>/Users/aniket/Desktop/The Ken/logs/launchd_error.log</string>
    
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
```

### Load and manage

```bash
# Load (start) the service
launchctl load ~/Library/LaunchAgents/com.theken.crawler.plist

# Unload (stop) the service
launchctl unload ~/Library/LaunchAgents/com.theken.crawler.plist

# Check status
launchctl list | grep theken

# Run immediately (for testing)
launchctl start com.theken.crawler
```

## Method 4: Docker + Cron (Advanced)

For containerized deployment.

**Dockerfile** (example):
```dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    wget \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt && playwright install --with-deps chromium

COPY . .

CMD ["python", "scheduler.py"]
```

## Monitoring & Alerts

### Check Crawler Health

```bash
# View recent activity
tail -n 50 crawler.log

# Check database stats
sqlite3 crawl_state.db "SELECT status, COUNT(*) FROM crawl_history GROUP BY status;"

# View recent failures
sqlite3 crawl_state.db "SELECT url, error, timestamp FROM crawl_history WHERE status='failed' ORDER BY timestamp DESC LIMIT 10;"
```

### Email Notifications (Add to scripts)

```bash
# Add to auto_crawl.sh after crawl
if [ $EXIT_CODE -ne 0 ]; then
    echo "Crawl failed at $(date)" | mail -s "Ken Crawler Failed" your@email.com
fi
```

### Webhook Notifications

Add to `scheduler.py` or create a wrapper:

```python
import requests

def notify_webhook(status, message):
    webhook_url = "YOUR_WEBHOOK_URL"  # Slack, Discord, etc.
    requests.post(webhook_url, json={"text": f"{status}: {message}"})
```

## Best Practices

### 1. Test First
Always test with `--limit` before full automation:
```bash
python ken_playwright_crawler.py crawl --articles-only --limit 5
```

### 2. Use Health Checks
Always run health check before automated crawls:
```bash
python ken_playwright_crawler.py healthcheck && \
python ken_playwright_crawler.py crawl --articles-only --resume
```

### 3. Monitor Logs
Set up log rotation:
```bash
# Add to crontab to keep logs manageable
0 0 * * 0 find /path/to/The\ Ken/logs -name "*.log" -mtime +30 -delete
```

### 4. Session Refresh
Auth sessions may expire. Set up weekly re-login reminder or monitor for auth failures.

### 5. Resume Flag
Always use `--resume` in automated crawls to skip already-downloaded content:
```bash
crawl --articles-only --resume
```

### 6. Resource Management
Limit concurrency for automated runs:
```bash
export KEN_CONCURRENCY=1
export KEN_DELAY=2.0
```

## Troubleshooting Automation

### Cron not running?
```bash
# Check cron logs
tail -f /var/log/system.log | grep cron  # macOS

# Ensure script has execute permissions
chmod +x auto_crawl.sh

# Test command manually
cd /path/to/The\ Ken && ./auto_crawl.sh
```

### Scheduler stops unexpectedly?
```bash
# Check scheduler log
tail -f scheduler.log

# Check state file
cat scheduler_state.json
```

### High failure rate?
```bash
# Re-authenticate
python ken_playwright_crawler.py login --headed

# Test with one URL
python ken_playwright_crawler.py crawl --limit 1

# Reduce concurrency
export KEN_CONCURRENCY=1
export KEN_DELAY=3.0
```

## Example Automation Workflows

### Workflow 1: Daily Incremental Crawl
```bash
# Run scheduler in background
nohup python scheduler.py --interval 24 &
```

### Workflow 2: Weekly Full Sync
```bash
# Crontab entry
0 3 * * 0 cd /path/to/The\ Ken && ./auto_crawl.sh
```

### Workflow 3: Continuous with Retry
```python
# Custom script
while True:
    run("python ken_playwright_crawler.py crawl --articles-only --resume")
    sleep(12 hours)
    run("python ken_playwright_crawler.py crawl --retry-failed")
    sleep(12 hours)
```

## Security Notes

- Never commit `auth.json` to version control
- Restrict file permissions: `chmod 600 auth.json`
- Use environment variables for sensitive config
- Rotate logs to prevent disk space issues
- Monitor for authentication failures
