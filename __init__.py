"""
Crawl4AI Pro - Web Crawling Wrapper
====================================

A wrapper I built around Crawl4AI to add some extra features:
- CAPTCHA solving (CapSolver, 2Captcha, Anti-Captcha)
- Proxy rotation and management
- AI-powered crawling with LLM
- Distributed crawling with Redis
- Multi-modal extraction (PDF, images, etc.)
- Vector store integration for RAG
- Error recovery
- Export to CSV, JSON, Excel, webhooks

Usage:
    from crawl4ai_pro import Crawler4AIPro
    
    crawler = Crawler4AIPro()
    result = await crawler.smart_crawl(
        "https://example.com",
        goal="Extract all product prices and names"
    )

Made by Adel - feel free to use and modify!
"""

__version__ = "1.0.0"
__author__ = "Adel"

from .client import Crawler4AIPro
from .captcha import CaptchaSolver, CaptchaType
from .proxy import ProxyManager, ProxyProvider
from .agent import AgenticCrawler, CrawlGoal
from .queue import DistributedQueue, CrawlJob
from .extraction import DataExtractor, ExtractionSchema
from .export import DataExporter, ExportFormat
from .recovery import ErrorRecovery, AdaptiveLearner
from .config import ProConfig

__all__ = [
    "Crawler4AIPro",
    "CaptchaSolver",
    "CaptchaType", 
    "ProxyManager",
    "ProxyProvider",
    "AgenticCrawler",
    "CrawlGoal",
    "DistributedQueue",
    "CrawlJob",
    "DataExtractor",
    "ExtractionSchema",
    "DataExporter",
    "ExportFormat",
    "ErrorRecovery",
    "AdaptiveLearner",
    "ProConfig",
]