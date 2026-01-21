#!/usr/bin/env python3
"""
Automated scheduler for The Ken crawler
Runs periodic crawls with health checks and error handling
"""
import asyncio
import subprocess
import sys
import time
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

# Configuration
CRAWL_INTERVAL_HOURS = 24  # Run every 24 hours
HEALTH_CHECK_BEFORE_CRAWL = True
MAX_CONSECUTIVE_FAILURES = 3
CRAWL_COMMAND = [
    sys.executable, "ken_playwright_crawler.py", 
    "crawl", "--articles-only", "--resume"
]
HEALTHCHECK_COMMAND = [
    sys.executable, "ken_playwright_crawler.py", "healthcheck"
]

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('scheduler.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class CrawlScheduler:
    def __init__(self):
        self.state_file = Path("scheduler_state.json")
        self.state = self.load_state()
        self.consecutive_failures = 0
    
    def load_state(self):
        """Load scheduler state from file"""
        if self.state_file.exists():
            try:
                with open(self.state_file) as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load state: {e}")
        return {
            "last_crawl": None,
            "last_success": None,
            "total_runs": 0,
            "total_failures": 0
        }
    
    def save_state(self):
        """Save scheduler state to file"""
        try:
            with open(self.state_file, 'w') as f:
                json.dump(self.state, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save state: {e}")
    
    def run_command(self, cmd, description):
        """Run a command and return success status"""
        logger.info(f"Running: {description}")
        try:
            result = subprocess.run(
                cmd, 
                capture_output=True, 
                text=True,
                timeout=3600  # 1 hour timeout
            )
            if result.returncode == 0:
                logger.info(f"✓ {description} completed successfully")
                return True
            else:
                logger.error(f"✗ {description} failed with code {result.returncode}")
                logger.error(f"Error output: {result.stderr[:500]}")
                return False
        except subprocess.TimeoutExpired:
            logger.error(f"✗ {description} timed out")
            return False
        except Exception as e:
            logger.error(f"✗ {description} error: {e}")
            return False
    
    def should_run_now(self):
        """Check if it's time to run a crawl"""
        if not self.state["last_crawl"]:
            return True
        
        last_crawl = datetime.fromisoformat(self.state["last_crawl"])
        elapsed = datetime.now() - last_crawl
        return elapsed >= timedelta(hours=CRAWL_INTERVAL_HOURS)
    
    def run_crawl_cycle(self):
        """Run a complete crawl cycle with health check"""
        logger.info("="*60)
        logger.info(f"Starting crawl cycle at {datetime.now()}")
        logger.info("="*60)
        
        # Health check first
        if HEALTH_CHECK_BEFORE_CRAWL:
            if not self.run_command(HEALTHCHECK_COMMAND, "Health check"):
                logger.error("Health check failed - skipping crawl")
                self.consecutive_failures += 1
                self.state["total_failures"] += 1
                self.save_state()
                return False
        
        # Run the crawl
        success = self.run_command(CRAWL_COMMAND, "Crawl")
        
        # Update state
        self.state["last_crawl"] = datetime.now().isoformat()
        self.state["total_runs"] += 1
        
        if success:
            self.state["last_success"] = datetime.now().isoformat()
            self.consecutive_failures = 0
            logger.info(f"✓ Crawl cycle completed successfully")
        else:
            self.consecutive_failures += 1
            self.state["total_failures"] += 1
            logger.error(f"✗ Crawl cycle failed (consecutive failures: {self.consecutive_failures})")
        
        self.save_state()
        
        # Check if we should stop due to repeated failures
        if self.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            logger.error(f"Maximum consecutive failures ({MAX_CONSECUTIVE_FAILURES}) reached")
            logger.error("Please check the crawler manually")
            return False
        
        return True
    
    def run_forever(self):
        """Run the scheduler indefinitely"""
        logger.info("Scheduler started")
        logger.info(f"Crawl interval: {CRAWL_INTERVAL_HOURS} hours")
        logger.info(f"Health check enabled: {HEALTH_CHECK_BEFORE_CRAWL}")
        
        while True:
            try:
                if self.should_run_now():
                    if not self.run_crawl_cycle():
                        if self.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                            logger.error("Too many failures - stopping scheduler")
                            break
                    
                    # Calculate next run time
                    next_run = datetime.now() + timedelta(hours=CRAWL_INTERVAL_HOURS)
                    logger.info(f"Next crawl scheduled for: {next_run}")
                
                # Sleep for 5 minutes, then check again
                time.sleep(300)
                
            except KeyboardInterrupt:
                logger.info("Scheduler stopped by user")
                break
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                time.sleep(300)  # Wait before retrying
    
    def run_once(self):
        """Run a single crawl cycle immediately"""
        logger.info("Running single crawl cycle")
        return self.run_crawl_cycle()

def main():
    import argparse
    
    global CRAWL_INTERVAL_HOURS
    
    parser = argparse.ArgumentParser(description="Automated scheduler for The Ken crawler")
    parser.add_argument("--once", action="store_true", 
                       help="Run once and exit (for testing)")
    parser.add_argument("--interval", type=int, default=CRAWL_INTERVAL_HOURS,
                       help=f"Crawl interval in hours (default: {CRAWL_INTERVAL_HOURS})")
    
    args = parser.parse_args()
    
    # Update interval if specified
    if args.interval != CRAWL_INTERVAL_HOURS:
        CRAWL_INTERVAL_HOURS = args.interval
    
    scheduler = CrawlScheduler()
    
    if args.once:
        success = scheduler.run_once()
        sys.exit(0 if success else 1)
    else:
        scheduler.run_forever()

if __name__ == "__main__":
    main()
