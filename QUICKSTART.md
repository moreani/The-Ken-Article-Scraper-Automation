# Quick Start Guide

## First Time Setup (5 minutes)

```bash
# 1. Install dependencies
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# 2. Login and save session
python ken_playwright_crawler.py login --headed
# (Login in browser, press ENTER when done)

# 3. Test everything works
python ken_playwright_crawler.py healthcheck

# 4. Test crawl (10 articles)
python ken_playwright_crawler.py crawl --articles-only --limit 10
```

## Daily Usage

```bash
# Regular crawl (resumes automatically)
python ken_playwright_crawler.py crawl --articles-only --resume

# Check what failed and retry
python ken_playwright_crawler.py crawl --retry-failed
```

## Automation Setup

```bash
# Make script executable
chmod +x auto_crawl.sh

# Test it
./auto_crawl.sh

# Add to crontab for daily runs at 2 AM
crontab -e
# Add line: 0 2 * * * /path/to/The\ Ken/auto_crawl.sh
```

## Common Commands

| Command | Purpose |
|---------|---------|
| `crawl --dry-run` | Preview what will be crawled |
| `crawl --limit 10` | Crawl only 10 URLs (testing) |
| `crawl --resume` | Skip already-crawled URLs |
| `crawl --retry-failed` | Retry only failed URLs |
| `healthcheck` | Validate auth and connectivity |

## Files to Know

- `auth.json` - Your login session (keep private!)
- `crawl_state.db` - Tracks what's been crawled
- `crawler.log` - Detailed log file
- `out_html/` - Downloaded articles
- `crawl_report_*.json` - Crawl statistics

## Troubleshooting

**"auth.json not found"**
→ Run `python ken_playwright_crawler.py login --headed`

**Health check fails**
→ Re-login: `python ken_playwright_crawler.py login --headed`

**Check failed URLs**
```bash
sqlite3 crawl_state.db "SELECT url, error FROM crawl_history WHERE status='failed' LIMIT 10;"
```

**View real-time progress**
```bash
tail -f crawler.log
```
