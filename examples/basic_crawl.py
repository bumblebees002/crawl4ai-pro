#!/usr/bin/env python3
"""
Basic Crawling Example
Demonstrates simple crawling with Crawler4AI Pro
"""

import asyncio
from crawl4ai_pro import Crawler4AIPro

async def main():
    # Initialize the crawler
    async with Crawler4AIPro() as crawler:
        # Check health
        health = await crawler.health_check()
        print(f"Crawl4AI Status: {'✓ Healthy' if health['crawl4ai'] else '✗ Not available'}")
        
        if not health['crawl4ai']:
            print("Make sure Crawl4AI Docker is running: docker start crawl4ai")
            return
        
        # Simple crawl
        print("\n--- Basic Crawl ---")
        result = await crawler.crawl("https://example.com")
        
        if result.success:
            print(f"Title: {result.title}")
            print(f"Status: {result.status_code}")
            print(f"Crawl time: {result.crawl_time:.2f}s")
            print(f"Content length: {len(result.markdown)} chars")
            print(f"Internal links: {len(result.internal_links)}")
            print(f"External links: {len(result.external_links)}")
        else:
            print(f"Crawl failed: {result.error}")
        
        # Crawl multiple URLs
        print("\n--- Multiple URLs ---")
        urls = [
            "https://httpbin.org/html",
            "https://httpbin.org/json",
            "https://httpbin.org/xml"
        ]
        
        results = await crawler.crawl_many(urls, concurrency=3)
        
        for r in results:
            status = "✓" if r.success else "✗"
            print(f"{status} {r.url}: {r.title or r.error}")

if __name__ == "__main__":
    asyncio.run(main())