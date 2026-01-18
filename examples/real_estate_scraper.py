#!/usr/bin/env python3
"""
Real Estate Lead Scraper Example
Demonstrates a complete real estate scraping workflow with:
- Smart crawling to find listings
- Structured data extraction
- Export to multiple formats
- Proxy rotation for avoiding blocks
"""

import asyncio
import os
from crawl4ai_pro import (
    Crawler4AIPro, 
    ProConfig, 
    ExtractionSchema,
    ExportFormat
)

# Define extraction schema for real estate listings
LISTING_SCHEMA = ExtractionSchema(
    name="real_estate_listing",
    fields={
        "title": {"type": "string", "required": True, "description": "Property title"},
        "price": {"type": "string", "required": True, "description": "Listing price"},
        "address": {"type": "string", "required": True, "description": "Property address"},
        "bedrooms": {"type": "integer", "description": "Number of bedrooms"},
        "bathrooms": {"type": "integer", "description": "Number of bathrooms"},
        "sqft": {"type": "integer", "description": "Square footage"},
        "agent_name": {"type": "string", "description": "Listing agent name"},
        "agent_phone": {"type": "string", "description": "Agent phone number"},
        "agent_email": {"type": "string", "description": "Agent email"},
        "description": {"type": "string", "description": "Property description"},
        "features": {"type": "list", "description": "Property features"},
        "images": {"type": "list", "description": "Image URLs"},
    }
)

async def main():
    # Configure the crawler
    config = ProConfig.from_env()
    
    # Enable features for real estate scraping
    config.extraction.extract_images = True
    config.extraction.extract_structured_data = True
    
    # If you have proxy credentials, enable them
    # config.proxy.brightdata_api_key = "your-key"
    # config.proxy.custom_proxies = ["http://proxy1:8080", "http://proxy2:8080"]
    
    # If you have CAPTCHA solver credentials
    # config.captcha.capsolver_api_key = "your-key"
    
    async with Crawler4AIPro(config=config) as crawler:
        print("=" * 60)
        print("REAL ESTATE LEAD SCRAPER")
        print("=" * 60)
        
        # Check health
        health = await crawler.health_check()
        if not health['crawl4ai']:
            print("❌ Crawl4AI not available. Start with: docker start crawl4ai")
            return
        
        print(f"✓ Crawl4AI: {health.get('crawl4ai_version', 'connected')}")
        print(f"✓ Proxies: {health.get('proxy_stats', {}).get('total_proxies', 0)} available")
        
        # Example: Scrape a real estate listing page
        # Replace with actual real estate URLs
        test_urls = [
            "https://httpbin.org/html",  # Placeholder - replace with real URLs
        ]
        
        print(f"\n--- Scraping {len(test_urls)} listings ---")
        
        all_listings = []
        
        for url in test_urls:
            print(f"\nProcessing: {url}")
            
            # Extract with schema
            extraction = await crawler.extract(
                url,
                schema=LISTING_SCHEMA,
                llm_prompt="""
                Extract real estate listing information from this page.
                Look for: property title, price, address, bedrooms, bathrooms,
                square footage, agent contact info, and property features.
                Return as JSON matching the schema.
                """
            )
            
            if extraction.success:
                print(f"  ✓ Extracted: {extraction.title}")
                if extraction.structured_data:
                    all_listings.append({
                        "url": url,
                        "title": extraction.title,
                        **extraction.structured_data
                    })
                    print(f"  ✓ Data fields: {list(extraction.structured_data.keys())}")
            else:
                print(f"  ✗ Failed: {extraction.error}")
        
        # Export results
        if all_listings:
            print(f"\n--- Exporting {len(all_listings)} listings ---")
            
            # Export to JSON
            json_result = await crawler.export(
                all_listings,
                format=ExportFormat.JSON,
                output_path="real_estate_leads.json"
            )
            print(f"✓ JSON: {json_result.output_path} ({json_result.file_size} bytes)")
            
            # Export to CSV
            csv_result = await crawler.export(
                all_listings,
                format=ExportFormat.CSV,
                output_path="real_estate_leads.csv"
            )
            print(f"✓ CSV: {csv_result.output_path} ({csv_result.file_size} bytes)")
            
            # Export to Excel
            excel_result = await crawler.export(
                all_listings,
                format=ExportFormat.EXCEL,
                output_path="real_estate_leads.xlsx"
            )
            print(f"✓ Excel: {excel_result.output_path} ({excel_result.file_size} bytes)")
        
        print("\n--- Crawler Stats ---")
        stats = crawler.get_stats()
        print(f"Learned domains: {stats.get('learned_domains', 0)}")
        if 'proxies' in stats:
            print(f"Proxy success rate: {stats['proxies'].get('success_rate', 0)*100:.1f}%")

async def smart_real_estate_search():
    """
    Example: Use smart crawling to find real estate listings
    """
    config = ProConfig.from_env()
    
    if not config.llm.api_key:
        print("LLM API key required for smart crawling")
        return
    
    async with Crawler4AIPro(config=config) as crawler:
        print("\n" + "=" * 60)
        print("SMART REAL ESTATE SEARCH")
        print("=" * 60)
        
        # Define search goal
        results = await crawler.smart_crawl(
            start_url="https://www.example-realestate.com",  # Replace with real URL
            goal="""
            Find all 2-3 bedroom apartments for rent in Dubai Marina 
            under AED 150,000 per year. Extract:
            - Property title and address
            - Monthly/yearly rent
            - Number of bedrooms and bathrooms
            - Square footage
            - Agent contact information
            - Key amenities
            """,
            max_pages=30,
            max_depth=3
        )
        
        print(f"\nSearch completed!")
        print(f"Status: {results['status']}")
        print(f"Pages crawled: {results['pages_crawled']}")
        print(f"Listings found: {len(results.get('raw_data', []))}")
        
        # Export results
        if results.get('raw_data'):
            async with Crawler4AIPro(config=config) as exporter:
                await exporter.export(
                    results['raw_data'],
                    format=ExportFormat.JSON,
                    output_path="dubai_marina_listings.json"
                )
                print("✓ Results exported to dubai_marina_listings.json")

if __name__ == "__main__":
    asyncio.run(main())
    # Uncomment to run smart search:
    # asyncio.run(smart_real_estate_search())