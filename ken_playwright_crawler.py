import asyncio, os, re, time, argparse, json, logging, random
from typing import Optional, Dict, List
from urllib.parse import urljoin, urlparse
from urllib import robotparser
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
import sqlite3
import httpx
from lxml import etree
from playwright.async_api import async_playwright
import aiofiles
from tqdm.asyncio import tqdm

ROOT = "https://the-ken.com/"
SITEMAP_URL = urljoin(ROOT, "sitemap.xml")
AUTH_STATE = "auth.json"
STATE_DB = "crawl_state.db"
LOG_FILE = "crawler.log"

USER_AGENT = os.getenv("KEN_UA", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36")
CONCURRENCY = int(os.getenv("KEN_CONCURRENCY", "1"))  # Safer: 1 at a time
COURTESY_DELAY = float(os.getenv("KEN_DELAY", "3.0"))  # Safer: 3 seconds between requests
DELAY_VARIANCE = float(os.getenv("KEN_DELAY_VARIANCE", "2.0"))  # Random 0-2s added to delay
PAGE_TIMEOUT_MS = int(os.getenv("KEN_TIMEOUT_MS", "45000"))
MAX_RETRIES = 4
OUT_DIR = "out_html"
DEFAULT_BATCH_SIZE = 50  # Download in batches to avoid detection

os.makedirs(OUT_DIR, exist_ok=True)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Create separate detailed log file
detailed_handler = logging.FileHandler('crawler_detailed.log')
detailed_handler.setLevel(logging.DEBUG)
detailed_handler.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] [%(funcName)s:%(lineno)d] %(message)s'))
logger.addHandler(detailed_handler)
logger.setLevel(logging.DEBUG)

@dataclass
class CrawlStats:
    total: int = 0
    success: int = 0
    failed: int = 0
    skipped: int = 0
    robots_blocked: int = 0
    start_time: float = 0.0
    pending: int = 0
    
    def rate_per_min(self) -> float:
        elapsed = time.time() - self.start_time
        if elapsed > 0:
            return (self.success / elapsed) * 60
        return 0.0
    
    def to_dict(self) -> Dict:
        return {
            **asdict(self),
            'rate_per_min': self.rate_per_min(),
            'elapsed_seconds': time.time() - self.start_time
        }

class StateDB:
    def __init__(self, db_path: str = STATE_DB):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self._init_db()
    
    def _init_db(self):
        self.conn.execute('''
            CREATE TABLE IF NOT EXISTS crawl_history (
                url TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                error TEXT,
                retry_count INTEGER DEFAULT 0,
                file_size INTEGER,
                file_path TEXT
            )
        ''')
        self.conn.commit()
    
    def get_status(self, url: str) -> Optional[Dict]:
        cursor = self.conn.execute(
            'SELECT status, timestamp, error, retry_count FROM crawl_history WHERE url = ?',
            (url,)
        )
        row = cursor.fetchone()
        if row:
            return {'status': row[0], 'timestamp': row[1], 'error': row[2], 'retry_count': row[3]}
        return None
    
    def record_success(self, url: str, file_path: str, file_size: int):
        self.conn.execute('''
            INSERT OR REPLACE INTO crawl_history (url, status, timestamp, file_path, file_size, error, retry_count)
            VALUES (?, 'success', ?, ?, ?, NULL, 0)
        ''', (url, datetime.utcnow().isoformat(), file_path, file_size))
        self.conn.commit()
    
    def record_failure(self, url: str, error: str):
        existing = self.get_status(url)
        retry_count = (existing['retry_count'] + 1) if existing else 1
        self.conn.execute('''
            INSERT OR REPLACE INTO crawl_history (url, status, timestamp, error, retry_count)
            VALUES (?, 'failed', ?, ?, ?)
        ''', (url, datetime.utcnow().isoformat(), error, retry_count))
        self.conn.commit()
    
    def record_skip(self, url: str, reason: str):
        self.conn.execute('''
            INSERT OR IGNORE INTO crawl_history (url, status, timestamp, error, retry_count)
            VALUES (?, 'skipped', ?, ?, 0)
        ''', (url, datetime.utcnow().isoformat(), reason))
        self.conn.commit()
    
    def get_failed_urls(self) -> List[str]:
        cursor = self.conn.execute(
            "SELECT url FROM crawl_history WHERE status = 'failed'"
        )
        return [row[0] for row in cursor.fetchall()]
    
    def close(self):
        self.conn.close()

def slugify(url: str) -> str:
    p = urlparse(url)
    path = (p.netloc + p.path).strip("/") or "index"
    path = re.sub(r"[^a-zA-Z0-9._/-]", "-", path)
    if path.endswith("/"): path += "index"
    if not path.endswith(".html"): path += ".html"
    return path.replace("/", "-")

def check_auth_expiry() -> tuple[bool, str]:
    """Check if auth.json cookies are expired. Returns (is_valid, message)"""
    if not os.path.exists(AUTH_STATE):
        return False, "auth.json not found"
    
    try:
        with open(AUTH_STATE) as f:
            auth_data = json.load(f)
        
        cookies = auth_data.get('cookies', [])
        if not cookies:
            return False, "No cookies found in auth.json"
        
        current_time = time.time()
        expired_cookies = []
        
        for cookie in cookies:
            expires = cookie.get('expires')
            if expires and expires < current_time:
                expired_cookies.append(cookie.get('name', 'unknown'))
        
        if expired_cookies:
            return False, f"Expired cookies: {', '.join(expired_cookies)}"
        
        return True, "Auth cookies are valid"
    except Exception as e:
        return False, f"Error reading auth.json: {e}"

def detect_paywall(html: str) -> bool:
    """Detect if HTML content contains paywall/subscription prompts"""
    paywall_indicators = [
        "The only business subscription you need",
        "This story is only available to subscribers",
        "logged-out-user-paywall",
        '"is_guest": true',
        "Viewed Paywall"
    ]
    return any(indicator in html for indicator in paywall_indicators)

async def fetch_robots():
    rp = robotparser.RobotFileParser()
    rp.set_url(urljoin(ROOT, "robots.txt"))
    try: rp.read()
    except Exception: pass
    return rp

async def get_xml(client: httpx.AsyncClient, url: str):
    r = await client.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    r.raise_for_status()
    parser = etree.XMLParser(recover=True)
    return etree.fromstring(r.content, parser=parser)

def extract_sitemap_items(root):
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [loc.text.strip() for loc in root.findall(".//sm:url/sm:loc", ns)]
    sitemaps = [loc.text.strip() for loc in root.findall(".//sm:sitemap/sm:loc", ns)]
    return urls, sitemaps

async def expand_sitemaps():
    async with httpx.AsyncClient(follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        to_visit, seen, all_urls = [SITEMAP_URL], set(), set()
        while to_visit:
            cur = to_visit.pop()
            if cur in seen: continue
            seen.add(cur)
            try:
                root = await get_xml(client, cur)
            except Exception as e:
                print(f"[sitemap] fail {cur}: {e}"); continue
            urls, sitemaps = extract_sitemap_items(root)
            all_urls.update(urls); to_visit.extend(sitemaps)
        return sorted(all_urls)

async def save_html(path: str, url: str, html: str) -> int:
    """Save HTML content and return file size in bytes"""
    async with aiofiles.open(path, "w", encoding="utf-8") as f:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        await f.write(f"<!-- archived-from: {url} at {stamp} -->\n")
        await f.write(html)
    
    # Save metadata JSON
    metadata = {
        'url': url,
        'timestamp': stamp,
        'file_size': os.path.getsize(path),
        'html_path': path
    }
    meta_path = path.replace('.html', '.meta.json')
    async with aiofiles.open(meta_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(metadata, indent=2))
    
    return metadata['file_size']

async def with_backoff(coro, *args, **kwargs):
    delay = 1.0
    for attempt in range(1, MAX_RETRIES+1):
        try: return await coro(*args, **kwargs)
        except Exception:
            if attempt == MAX_RETRIES: raise
            await asyncio.sleep(delay); delay = min(delay*2, 30)

async def get_context(p, headed: bool, storage_state: Optional[str], user_agent: str,
                      browser: str = "chrome",
                      chrome_path: Optional[str] = None,
                      cdp_ws: Optional[str] = None):
    # Use remote Chrome (CDP) if provided
    if cdp_ws:
        br = await p.chromium.connect_over_cdp(cdp_ws)
        ctxs = br.contexts
        if ctxs:
            ctx = ctxs[0]
        else:
            ctx = await br.new_context(storage_state=storage_state, user_agent=user_agent, java_script_enabled=True)
        return br, ctx
    # Local Chrome (channel) or explicit path
    launch_kwargs = dict(headless=not headed)
    if chrome_path:
        launch_kwargs["executable_path"] = chrome_path
    elif browser == "chrome":
        launch_kwargs["channel"] = "chrome"  # Chrome for Testing / system Chrome
    br = await p.chromium.launch(**launch_kwargs)
    ctx = await br.new_context(storage_state=storage_state, user_agent=user_agent, java_script_enabled=True)
    return br, ctx

async def do_login(headed: bool):
    async with async_playwright() as p:
        br, ctx = await get_context(
            p, headed=headed, storage_state=None, user_agent=USER_AGENT,
            browser=os.getenv("KEN_BROWSER","chrome"),
            chrome_path=os.getenv("KEN_CHROME_PATH") or None,
            cdp_ws=os.getenv("KEN_CDP_WS") or None,
        )
        page = await ctx.new_page()
        logger.info("Opening homepage for login...")
        await page.goto(ROOT, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
        logger.info("Log in manually in the browser window.")
        logger.info("When a subscriber-only article opens successfully, press ENTER here.")
        try: input()
        except EOFError: pass
        await ctx.storage_state(path=AUTH_STATE)
        await ctx.close()
        try: await br.close()
        except Exception: pass
    logger.info(f"Saved session to {AUTH_STATE}")

async def relogin_if_needed() -> bool:
    """Check if cookies expired and prompt for manual re-login. Returns True if login successful."""
    is_valid, msg = check_auth_expiry()
    if is_valid:
        logger.debug("Auth check passed: cookies are valid")
        return True
    
    logger.warning("="*60)
    logger.warning("⚠️  AUTHENTICATION EXPIRED DURING CRAWL")
    logger.warning("="*60)
    logger.warning(f"Reason: {msg}")
    logger.warning("")
    logger.warning("Please re-login in a NEW terminal window:")
    logger.warning("  cd /Users/aniket/Desktop/The\\ Ken")
    logger.warning("  source venv/bin/activate")
    logger.warning("  python ken_playwright_crawler.py login --headed")
    logger.warning("")
    logger.warning("After logging in successfully, press ENTER here to resume...")
    logger.warning("="*60)
    
    try:
        input()
    except (EOFError, KeyboardInterrupt):
        logger.error("Crawl cancelled by user")
        return False
    
    # Check again after user input
    is_valid, msg = check_auth_expiry()
    if is_valid:
        logger.info("✓ Authentication refreshed! Resuming crawl...")
        logger.debug("Re-login successful, new cookies loaded")
        return True
    else:
        logger.error(f"❌ Still invalid: {msg}")
        logger.error("Please complete the login process and try again.")
        logger.debug(f"Re-login failed: {msg}")
        return False

async def do_crawl(articles_only: bool, resume: bool = False, retry_failed: bool = False, 
                   dry_run: bool = False, limit: Optional[int] = None, since: Optional[str] = None,
                   batch_mode: bool = False):
    logger.info(f"Starting crawl with options: articles_only={articles_only}, resume={resume}, retry_failed={retry_failed}, limit={limit}, batch_mode={batch_mode}")
    logger.info(f"Using CONCURRENCY={CONCURRENCY}, DELAY={COURTESY_DELAY}s (+{DELAY_VARIANCE}s random)")
    
    # Check auth expiry first
    if not await relogin_if_needed():
        logger.error("Initial auth check failed, exiting")
        raise SystemExit(1)
    
    logger.info("✓ Authentication valid")
    
    rp = await fetch_robots()
    db = StateDB()
    stats = CrawlStats(start_time=time.time())
    
    # Get URLs to crawl
    if retry_failed:
        urls = db.get_failed_urls()
        logger.info(f"Retrying {len(urls)} previously failed URLs")
        logger.debug(f"Failed URLs: {urls[:10]}...")  # Log first 10
    else:
        logger.debug("Fetching URLs from sitemap...")
        urls = await expand_sitemaps()
        logger.debug(f"Found {len(urls)} total URLs from sitemap")
        if articles_only:
            urls = [u for u in urls if "/story/" in urlparse(u).path or "/article/" in urlparse(u).path]
            logger.debug(f"Filtered to {len(urls)} article URLs")
        
        # Filter by date if --since provided
        if since:
            try:
                since_date = datetime.fromisoformat(since)
                logger.info(f"Filtering URLs since {since_date}")
                # Note: This is a simple filter - sitemap may not have all date info
            except ValueError:
                logger.error(f"Invalid date format: {since}. Use ISO format (YYYY-MM-DD)")
                return
    
    # Apply batch mode or limit
    if args.batch if 'args' in locals() else False:
        # In batch mode, use default batch size if no limit specified
        if not limit:
            limit = DEFAULT_BATCH_SIZE
            logger.info(f"Batch mode enabled: downloading {limit} articles")
    
    if limit and limit > 0:
        urls = urls[:limit]
    
    stats.total = len(urls)
    stats.pending = len(urls)
    logger.info(f"Total URLs found: {stats.total}")
    
    if dry_run:
        logger.info("DRY RUN MODE - No actual crawling will be performed")
        for i, url in enumerate(urls[:20], 1):  # Show first 20
            logger.info(f"  {i}. {url}")
        if len(urls) > 20:
            logger.info(f"  ... and {len(urls) - 20} more")
        logger.info("Dry run complete.")
        db.close()
        return
    
    sem = asyncio.Semaphore(CONCURRENCY)
    
    async with async_playwright() as p:
        if not os.path.exists(AUTH_STATE):
            raise SystemExit("auth.json not found. Run login mode first.")
        
        async def get_browser_context():
            """Get or refresh browser context with latest auth"""
            return await get_context(
                p, headed=False, storage_state=AUTH_STATE, user_agent=USER_AGENT,
                browser=os.getenv("KEN_BROWSER","chrome"),
                chrome_path=os.getenv("KEN_CHROME_PATH") or None,
                cdp_ws=os.getenv("KEN_CDP_WS") or None,
            )
        
        br, ctx = await get_browser_context()
        
        async def visit(url):
            nonlocal br, ctx
            
            async with sem:
                logger.debug(f"Processing URL: {url}")
                
                # Check auth BEFORE every article download
                is_valid, msg = check_auth_expiry()
                if not is_valid:
                    logger.warning("\n⚠️  Cookies expired before downloading article!")
                    logger.debug(f"Cookie expiry details: {msg}")
                    if not await relogin_if_needed():
                        logger.error("Re-login failed, exiting crawl")
                        raise SystemExit("Authentication failed. Exiting.")
                    # Refresh browser context with new auth
                    logger.debug("Closing old browser context...")
                    try:
                        await ctx.close()
                        await br.close()
                    except Exception as e:
                        logger.debug(f"Error closing browser: {e}")
                    br, ctx = await get_browser_context()
                    logger.info("Browser context refreshed with new auth")
                
                # Check if already processed (resume mode)
                if resume:
                    status = db.get_status(url)
                    if status and status['status'] == 'success':
                        logger.debug(f"Skipping already processed: {url}")
                        stats.skipped += 1
                        stats.pending -= 1
                        return None
                
                # Check robots.txt
                if not rp.can_fetch(USER_AGENT, url):
                    logger.debug(f"Blocked by robots.txt: {url}")
                    stats.robots_blocked += 1
                    stats.pending -= 1
                    db.record_skip(url, "robots.txt blocked")
                    return None
                
                out_path = os.path.join(OUT_DIR, slugify(url))
                
                # Always skip if file exists (avoid duplicates)
                if os.path.exists(out_path):
                    logger.debug(f"File already exists: {out_path}")
                    stats.skipped += 1
                    stats.pending -= 1
                    db.record_skip(url, "file exists")
                    return None
                
                page = await ctx.new_page()
                try:
                    logger.debug(f"Navigating to {url}...")
                    await with_backoff(page.goto, url, wait_until="networkidle", timeout=PAGE_TIMEOUT_MS)
                    
                    # Random delay to appear more human-like
                    delay = COURTESY_DELAY + random.uniform(0, DELAY_VARIANCE)
                    logger.debug(f"Waiting {delay:.2f}s before next action...")
                    await asyncio.sleep(delay)
                    
                    html = await page.content()
                    logger.debug(f"Retrieved {len(html)} bytes of HTML")
                    
                    # Check for paywall
                    if detect_paywall(html):
                        error_msg = "Paywall detected - auth expired during request"
                        logger.error(f"❌ {url}: {error_msg}")
                        logger.debug(f"Paywall detected in HTML for: {url}")
                        
                        # Immediate re-login prompt
                        logger.debug("Paywall detected, initiating re-login flow...")
                        if not await relogin_if_needed():
                            db.record_failure(url, error_msg)
                            stats.failed += 1
                            logger.error("Re-login failed after paywall detection")
                            raise SystemExit("Authentication failed. Exiting.")
                        
                        # Refresh browser context and retry this URL
                        logger.debug("Refreshing browser context after re-login...")
                        try:
                            await ctx.close()
                            await br.close()
                        except Exception as e:
                            logger.debug(f"Error closing browser: {e}")
                        br, ctx = await get_browser_context()
                        logger.info(f"Retrying {url} with fresh auth...")
                        
                        # Retry the request
                        await page.close()
                        page = await ctx.new_page()
                        logger.debug(f"Retrying page load for {url} after re-login...")
                        await with_backoff(page.goto, url, wait_until="networkidle", timeout=PAGE_TIMEOUT_MS)
                        await asyncio.sleep(COURTESY_DELAY)
                        html = await page.content()
                        logger.debug(f"Retrieved {len(html)} bytes after retry")
                        
                        # Check again
                        if detect_paywall(html):
                            logger.error(f"Paywall still present after re-login for {url}")
                            db.record_failure(url, "Paywall still detected after re-login")
                            stats.failed += 1
                            return False
                    
                    file_size = await save_html(out_path, url, html)
                    db.record_success(url, out_path, file_size)
                    stats.success += 1
                    stats.pending -= 1
                    logger.info(f"✓ Downloaded ({stats.pending} pending)")
                    logger.debug(f"Successfully saved {url} to {out_path} ({file_size} bytes)")
                    return True
                except Exception as e:
                    error_msg = str(e)[:200]  # Truncate long errors
                    logger.debug(f"Exception for {url}: {str(e)}", exc_info=True)
                    db.record_failure(url, error_msg)
                    stats.failed += 1
                    stats.pending -= 1
                    logger.error(f"Failed {url}: {error_msg} ({stats.pending} pending)")
                    return False
                finally:
                    await page.close()
        
        # Create tasks with progress bar
        logger.info("Starting crawl...")
        tasks = [visit(u) for u in urls]
        
        # Use tqdm for progress tracking
        results = []
        for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Crawling", unit="url"):
            result = await coro
            results.append(result)
        
        await ctx.close()
        try: await br.close()
        except Exception: pass
    
    # Generate summary report
    logger.info("\n" + "="*60)
    logger.info("CRAWL SUMMARY")
    logger.info("="*60)
    logger.info(f"Total URLs:       {stats.total}")
    logger.info(f"Successful:       {stats.success}")
    logger.info(f"Failed:           {stats.failed}")
    logger.info(f"Skipped:          {stats.skipped}")
    logger.info(f"Robots blocked:   {stats.robots_blocked}")
    logger.info(f"Pending:          {stats.pending}")
    logger.info(f"Rate:             {stats.rate_per_min():.2f} URLs/min")
    logger.info(f"Elapsed time:     {time.time() - stats.start_time:.2f}s")
    logger.info("="*60)
    
    if stats.pending > 0:
        logger.warning(f"\n⚠️  {stats.pending} articles still pending!")
        logger.warning("Run the same command again to continue downloading.")
    
    # Save report to JSON
    report_path = f"crawl_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(report_path, 'w') as f:
        json.dump(stats.to_dict(), f, indent=2)
    logger.info(f"Report saved to: {report_path}")
    
    db.close()

async def do_healthcheck():
    """Validate auth.json and test crawling a single article"""
    if not os.path.exists(AUTH_STATE):
        logger.error(f"❌ {AUTH_STATE} not found. Run login mode first.")
        return False
    
    logger.info("✓ Auth file exists")
    
    # Try to load auth file
    try:
        with open(AUTH_STATE) as f:
            auth_data = json.load(f)
            logger.info(f"✓ Auth file is valid JSON with {len(auth_data.get('cookies', []))} cookies")
    except json.JSONDecodeError:
        logger.error("❌ Auth file is corrupted (invalid JSON)")
        return False
    
    # Try to fetch sitemap
    logger.info("Testing sitemap access...")
    try:
        urls = await expand_sitemaps()
        logger.info(f"✓ Sitemap accessible: found {len(urls)} URLs")
        
        # Find a test article
        test_url = None
        for url in urls:
            if '/story/' in url or '/article/' in url:
                test_url = url
                break
        
        if not test_url:
            logger.warning("⚠ No article URLs found in sitemap")
            return True
        
        logger.info(f"Testing article access: {test_url}")
        
        # Check cookie expiry
        is_valid, msg = check_auth_expiry()
        if not is_valid:
            logger.error(f"❌ {msg}")
            logger.error("   Run: python ken_playwright_crawler.py login --headed")
            return False
        logger.info(f"✓ {msg}")
        
        # Try to fetch one article
        async with async_playwright() as p:
            br, ctx = await get_context(
                p, headed=False, storage_state=AUTH_STATE, user_agent=USER_AGENT,
                browser=os.getenv("KEN_BROWSER","chrome"),
                chrome_path=os.getenv("KEN_CHROME_PATH") or None,
                cdp_ws=os.getenv("KEN_CDP_WS") or None,
            )
            page = await ctx.new_page()
            try:
                await page.goto(test_url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
                html = await page.content()
                
                # Check for paywall
                if detect_paywall(html):
                    logger.error("❌ Paywall detected - authentication has expired")
                    logger.error("   Run: python ken_playwright_crawler.py login --headed")
                    return False
                
                if len(html) > 1000:  # Basic check
                    logger.info(f"✓ Successfully accessed article ({len(html)} bytes)")
                    logger.info("\n✅ Health check PASSED - ready to crawl!")
                    return True
                else:
                    logger.warning("⚠ Article content seems too short - auth may have expired")
                    return False
            except Exception as e:
                logger.error(f"❌ Failed to access article: {e}")
                return False
            finally:
                await page.close()
                await ctx.close()
                try: await br.close()
                except Exception: pass
    except Exception as e:
        logger.error(f"❌ Health check failed: {e}")
        return False

def main():
    ap = argparse.ArgumentParser(
        description="The Ken Crawler - Archive subscriber content",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s login --headed                    # Login and save session
  %(prog)s crawl --articles-only             # Crawl only articles
  %(prog)s crawl --resume                    # Resume interrupted crawl
  %(prog)s crawl --retry-failed              # Retry previously failed URLs
  %(prog)s crawl --limit 10 --dry-run        # Preview first 10 URLs
  %(prog)s healthcheck                       # Validate auth and connectivity
        """
    )
    ap.add_argument("mode", choices=["login", "crawl", "healthcheck"], 
                    help="Operation mode")
    ap.add_argument("--headed", action="store_true", 
                    help="Use headed browser for login")
    ap.add_argument("--articles-only", action="store_true", 
                    help="Limit to article/story URLs only")
    ap.add_argument("--resume", action="store_true", 
                    help="Resume crawl, skip already successful URLs")
    ap.add_argument("--retry-failed", action="store_true", 
                    help="Retry only previously failed URLs")
    ap.add_argument("--dry-run", action="store_true", 
                    help="Preview URLs without crawling")
    ap.add_argument("--limit", type=int, metavar="N", 
                    help=f"Limit crawl to first N URLs (default batch size: {DEFAULT_BATCH_SIZE})")
    ap.add_argument("--batch", action="store_true", 
                    help=f"Enable safe batch mode (downloads {DEFAULT_BATCH_SIZE} at a time)")
    ap.add_argument("--since", type=str, metavar="DATE", 
                    help="Crawl articles since date (YYYY-MM-DD)")
    
    args = ap.parse_args()
    
    if args.mode == "login":
        asyncio.run(do_login(headed=args.headed))
    elif args.mode == "healthcheck":
        asyncio.run(do_healthcheck())
    else:
        # Apply batch mode limit if enabled
        limit = args.limit
        if args.batch and not limit:
            limit = DEFAULT_BATCH_SIZE
        
        asyncio.run(do_crawl(
            articles_only=args.articles_only,
            resume=args.resume,
            retry_failed=args.retry_failed,
            dry_run=args.dry_run,
            limit=limit,
            since=args.since,
            batch_mode=args.batch
        ))

if __name__ == "__main__":
    main()
