"""Scrapy settings — polite crawling, per the Phase 1 plan."""

BOT_NAME = "charaka_scraper"

SPIDER_MODULES = ["charaka_scraper.spiders"]
NEWSPIDER_MODULE = "charaka_scraper.spiders"

ROBOTSTXT_OBEY = True
DOWNLOAD_DELAY = 3
CONCURRENT_REQUESTS = 1
CONCURRENT_REQUESTS_PER_DOMAIN = 1

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 2
AUTOTHROTTLE_MAX_DELAY = 10
AUTOTHROTTLE_TARGET_CONCURRENCY = 1.0

USER_AGENT = "CharakaSamhitaRAGBot/1.0 (+educational-project)"

RETRY_ENABLED = True
RETRY_TIMES = 3
DOWNLOAD_TIMEOUT = 60

HTTPCACHE_ENABLED = False  # flip on with -s HTTPCACHE_ENABLED=1 while developing parsers
HTTPCACHE_DIR = "httpcache"
HTTPCACHE_EXPIRATION_SECS = 86400

ITEM_PIPELINES = {
    "charaka_scraper.pipelines.CleanTextPipeline": 100,
    "charaka_scraper.pipelines.ValidateDataPipeline": 200,
    "charaka_scraper.pipelines.SaveJsonPipeline": 300,
}

LOG_LEVEL = "INFO"
FEED_EXPORT_ENCODING = "utf-8"
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
