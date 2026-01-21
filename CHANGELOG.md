# Changelog

## Enhanced Version - December 2024

### 🤖 Automation Features

#### SQLite State Tracking
- **Database**: `crawl_state.db` tracks all URL crawl attempts
- **Fields**: URL, status (success/failed/skipped), timestamp, error message, retry count, file size
- **Enables**: Resume capability, retry-failed mode, crawl history analysis

#### Smart Resume & Retry
- `--resume`: Skip already-successful URLs automatically
- `--retry-failed`: Re-attempt only previously failed URLs
- `--limit N`: Crawl only first N URLs (perfect for testing)
- `--dry-run`: Preview what will be crawled without downloading
- `--since DATE`: Filter articles by date (YYYY-MM-DD format)

#### Health Check Mode
- New `healthcheck` command validates:
  - `auth.json` exists and is valid JSON
  - Sitemap is accessible
  - Can successfully fetch a test article
- Run before automated crawls to prevent wasted runs

#### Progress Tracking
- Real-time progress bar with `tqdm`
- Live statistics: success/failed/skipped/robots-blocked counts
- Crawl rate (URLs per minute)
- Estimated time remaining
- All stats saved to timestamped JSON reports

### 📊 Logging & Monitoring

#### Structured Logging
- Replaced all `print()` statements with proper `logging` module
- Log levels: INFO, WARNING, ERROR
- Dual output: console + `crawler.log` file
- Timestamps and context on all messages

#### Crawl Reports
- Auto-generated JSON reports: `crawl_report_YYYYMMDD_HHMMSS.json`
- Statistics: total URLs, success/fail counts, rate, elapsed time
- Historical tracking for analysis

#### Metadata Storage
- Each downloaded HTML gets companion `.meta.json` file
- Contains: URL, timestamp, file size, file path
- Enables content analysis and validation

### 🔧 Code Quality Improvements

#### Bug Fixes
- Fixed `args.headed or True` logic that always enabled headed mode
- Removed unused `aiohttp` dependency (using `httpx` instead)
- Added proper exception handling with context

#### Security
- Added `.gitignore` to protect sensitive files:
  - `auth.json` (session data)
  - `venv/` (virtual environment)
  - `*.db` (state databases)
  - `*.log` (log files)
  - Cache and temporary files

### 🚀 Automation Tools

#### Python Scheduler (`scheduler.py`)
- Runs crawls at configurable intervals (default: 24 hours)
- Built-in health checks before each crawl
- Tracks success/failure statistics in `scheduler_state.json`
- Stops after 3 consecutive failures
- Run as daemon: `nohup python scheduler.py &`
- Options:
  - `--once`: Run single crawl and exit
  - `--interval N`: Set interval in hours

#### Shell Script (`auto_crawl.sh`)
- Bash automation wrapper with health check
- Error handling and logging
- Cron-friendly output
- Auto-cleanup of old logs (30 days)
- Make executable: `chmod +x auto_crawl.sh`

### 📚 Documentation

#### README.md
- Comprehensive feature list
- Installation instructions
- Usage examples for all modes
- Environment variable configuration
- Cron job examples
- Troubleshooting guide

#### QUICKSTART.md
- 5-minute setup guide
- Common commands reference
- Daily usage patterns
- Quick troubleshooting

#### AUTOMATION.md
- 4 automation methods:
  1. Python scheduler (recommended)
  2. Cron jobs
  3. macOS launchd
  4. Docker + cron
- Monitoring and alerting examples
- Best practices
- Complete troubleshooting guide

### 🎯 New CLI Arguments

```bash
# Modes
login                 # Interactive login
crawl                 # Run crawl
healthcheck          # Validate setup

# Crawl Options
--articles-only      # Only crawl articles/stories
--resume             # Skip already-successful URLs
--retry-failed       # Retry only failed URLs
--dry-run           # Preview without crawling
--limit N           # Crawl only N URLs
--since DATE        # Filter by date (YYYY-MM-DD)
--headed            # Use visible browser (login)
```

### 📈 Performance & Reliability

#### Enhanced Error Handling
- Retry logic with exponential backoff (up to 4 attempts)
- Detailed error messages stored in database
- Graceful handling of timeouts, 404s, auth failures
- Interrupt-safe (Ctrl+C preserves state)

#### Concurrency Control
- Configurable via `KEN_CONCURRENCY` env var
- Semaphore-based limiting prevents overload
- Courtesy delays respect `robots.txt`

### 🔄 Migration from Old Version

No breaking changes! The enhanced version is fully backward compatible:

```bash
# Old usage still works
python ken_playwright_crawler.py login
python ken_playwright_crawler.py crawl --articles-only

# New features are additive
python ken_playwright_crawler.py crawl --articles-only --resume  # New!
```

### 📦 New Files

```
The Ken/
├── .gitignore                  # NEW: Security
├── README.md                   # NEW: Main documentation
├── QUICKSTART.md              # NEW: Quick reference
├── AUTOMATION.md              # NEW: Automation guide
├── CHANGELOG.md               # NEW: This file
├── scheduler.py               # NEW: Python scheduler
├── auto_crawl.sh             # NEW: Shell automation script
├── ken_playwright_crawler.py  # ENHANCED: All new features
├── requirements.txt           # UPDATED: Added tqdm
├── crawl_state.db            # NEW: Created on first crawl
├── crawler.log               # NEW: Created on first run
├── scheduler.log             # NEW: Created when scheduler runs
└── crawl_report_*.json       # NEW: Created after each crawl
```

### 🎉 Summary

**Before**: Basic crawler with manual operation
**After**: Fully automated system with:
- ✅ Resume capability
- ✅ Smart retry logic
- ✅ Progress tracking
- ✅ Health checks
- ✅ Comprehensive logging
- ✅ Multiple automation methods
- ✅ Complete documentation
- ✅ Production-ready monitoring

Perfect for hands-off, scheduled crawling with minimal maintenance!
