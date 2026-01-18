#!/usr/bin/env python3
"""
Smart/Agentic Crawling Example
Demonstrates goal-directed crawling with LLM decision-making
"""

import asyncio
import os
from crawl4ai_pro import Crawler4AIPro, ProConfig

async def main():
    # Configure with LLM support
    config = ProConfig.from_env()
    
    # You can also set these directly:
    # config.llm.api_key = "your-api-key"
    # config.llm.model = "gpt-4o-mini"
    # config.llm.base_url = "https://api.openai.com/v1"
    
    if not config.llm.api_key:
        print("⚠️  LLM API key not set. Set OPENAI_API_KEY or LLM_API_KEY environment variable.")
        print("   For local LLM, set config.llm.provider = 'local' and run Ollama")
        return
    
    async with Crawler4AIPro(config=config) as crawler:
        # Check health
        health = await crawler.health_check()
        if not health['crawl4ai']:
            print("Make sure Crawl4AI Docker is running")
            return
        
        print("=" * 60)
        print("SMART CRAWL DEMO - Goal-Directed Web Crawling")
        print("=" * 60)
        
        # Example 1: Quick question answering
        print("\n--- Quick Question Answering ---")
        answer = await crawler.ask(
            url="https://en.wikipedia.org/wiki/Python_(programming_language)",
            question="What year was Python first released and who created it?"
        )
        
        if answer['success']:
            print(f"Question: {answer['question']}")
            print(f"Answer: {answer['answer'][:500]}...")
        else:
            print("Failed to get answer")
        
        # Example 2: Goal-directed crawling
        print("\n--- Goal-Directed Crawling ---")
        print("Goal: Find information about Python web frameworks")
        
        results = await crawler.smart_crawl(
            start_url="https://wiki.python.org/moin/WebFrameworks",
            goal="Find the top 5 Python web frameworks with their key features and use cases",
            max_pages=10,
            max_depth=2
        )
        
        print(f"\nStatus: {results['status']}")
        print(f"Pages crawled: {results['pages_crawled']}")
        print(f"Time elapsed: {results['time_elapsed']:.2f}s")
        print(f"Goal completion: {results['goal_completion']*100:.1f}%")
        
        if 'results' in results:
            print("\n--- Synthesized Results ---")
            print(f"Summary: {results['results'].get('summary', 'N/A')}")
            print(f"Items found: {results['results'].get('total_found', 0)}")

if __name__ == "__main__":
    asyncio.run(main())