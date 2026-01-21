# The Ken Crawler

Automated web crawler for archiving subscriber content from The Ken using Playwright.

## Features

- 🔐 Session-based authentication with Playwright
- 📊 SQLite-based state tracking for resume capability
- 🔄 Smart retry logic for failed URLs
- 📈 Real-time progress tracking with tqdm
- 🤖 Automation-friendly (cron, scheduled tasks)
- 📝 Structured logging with file output
- 🎯 Flexible filtering (articles-only, date-based, limit)
- 💾 Metadata JSON for each archived page
- 📋 Automatic crawl summary reports

## Installation

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium
```

## Usage

### 1. Login (First Time Setup)

```bash
python ken_playwright_crawler.py login --headed
```

This opens a browser where you manually log in. Press ENTER after successful login. Session is saved to `auth.json`.

### 2. Health Check

Validate your session and connectivity before crawling:

```bash
python ken_playwright_crawler.py healthcheck
```

### 3. Crawl

**Basic crawl (articles only):**
```bash
python ken_playwright_crawler.py crawl --articles-only
```

**Preview without crawling:**
```bash
python ken_playwright_crawler.py crawl --articles-only --dry-run
```

**Limit for testing:**
```bash
python ken_playwright_crawler.py crawl --articles-only --limit 10
```

**Resume interrupted crawl:**
```bash
python ken_playwright_crawler.py crawl --articles-only --resume
```

**Retry failed URLs:**
```bash
python ken_playwright_crawler.py crawl --retry-failed
```

**Date-based filtering:**
```bash
python ken_playwright_crawler.py crawl --since 2024-01-01
```

## Configuration

Environment variables:

```bash
export KEN_UA="YourUserAgent/1.0"
export KEN_CONCURRENCY=3              # Concurrent requests
export KEN_DELAY=1.5                  # Delay between requests (seconds)
export KEN_TIMEOUT_MS=60000           # Page timeout (milliseconds)
export KEN_BROWSER=chrome             # Browser type
export KEN_CHROME_PATH=/path/to/chrome  # Custom Chrome path
export KEN_CDP_WS=ws://localhost:9222   # Remote Chrome via CDP
```

## Automation Examples

### Cron Job (Daily Incremental Crawl)

Add to crontab (`crontab -e`):

```bash
# Run daily at 2 AM
0 2 * * * cd /path/to/The\ Ken && ./venv/bin/python ken_playwright_crawler.py crawl --articles-only --resume >> logs/cron.log 2>&1
```

### Scheduled Script with Health Check

```bash
#!/bin/bash
cd /path/to/The\ Ken
source venv/bin/activate

# Health check first
python ken_playwright_crawler.py healthcheck
if [ $? -eq 0 ]; then
    # If healthy, crawl
    python ken_playwright_crawler.py crawl --articles-only --resume
else
    echo "Health check failed - skipping crawl"
    exit 1
fi
```

## Output Structure

```
The Ken/
├── out_html/                    # Archived HTML files
│   ├── the-ken.com-story-....html
│   └── the-ken.com-story-....meta.json
├── crawl_state.db              # SQLite state tracking
├── crawler.log                 # Detailed logs
├── crawl_report_*.json         # Summary reports
└── auth.json                   # Session data (keep secure!)
```

## Troubleshooting

**Session expired:**
```bash
# Re-login
python ken_playwright_crawler.py login --headed
```

**Check what failed:**
```bash
# View failed URLs in database
sqlite3 crawl_state.db "SELECT url, error FROM crawl_history WHERE status='failed';"

# Retry them
python ken_playwright_crawler.py crawl --retry-failed
```

**View logs:**
```bash
tail -f crawler.log
```

## Notes

- Respects `robots.txt`
- Implements courtesy delays between requests
- Stores session securely - **never commit `auth.json`** to version control
- Progress and state are saved continuously - safe to interrupt (Ctrl+C)
