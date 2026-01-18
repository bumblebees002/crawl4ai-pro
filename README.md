# Crawl4AI Pro 🕷️

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![CI](https://github.com/bumblebees002/crawl4ai-pro/actions/workflows/ci.yml/badge.svg)](https://github.com/bumblebees002/crawl4ai-pro/actions/workflows/ci.yml)

A wrapper I built around [Crawl4AI](https://github.com/unclecode/crawl4ai) to add some features I needed for my projects. Thought I'd share it in case others find it useful!

## Why I Made This

I was working on a web scraping project and kept running into the same problems:
- Sites blocking me with CAPTCHAs
- Getting rate limited without proxies
- Wanting to use AI to extract specific data

So I built this wrapper to handle all that stuff automatically. It's not perfect, but it works pretty well for my use cases.

## Features

### 🔓 CAPTCHA Solving
Integrates with CapSolver, 2Captcha, and Anti-Captcha. Auto-detects Cloudflare, reCAPTCHA, hCaptcha, etc.

### 🌐 Proxy Rotation
Works with Bright Data, Oxylabs, IPRoyal, SmartProxy, or your own proxy list. Handles rotation, health checks, and ban detection.

### 🤖 AI-Powered Crawling
Tell it what you want in plain English and it figures out how to get it. Uses OpenAI or any compatible API.

### 📊 Distributed Crawling
Redis-based queue for running multiple crawlers. Good for bigger jobs.

### 🎬 Multi-Modal Extraction
Can handle images, PDFs, videos (transcription), and structured data.

### 🧠 Vector Store Integration
Export to ChromaDB, Pinecone, Weaviate, or Qdrant for RAG applications.

### 📤 Export Options
JSON, CSV, Excel, Parquet, Markdown, HTML reports, or webhooks.

## Installation

```bash
pip install crawl4ai-pro
```

Or with all optional dependencies:
```bash
pip install crawl4ai-pro[all]
```

## Quick Start

First, make sure Crawl4AI is running:
```bash
docker run -d --name crawl4ai -p 11235:11235 unclecode/crawl4ai:latest
```

Then:

```python
import asyncio
from crawl4ai_pro import Crawler4AIPro

async def main():
    async with Crawler4AIPro() as crawler:
        result = await crawler.crawl("https://example.com")
        print(result.markdown)

asyncio.run(main())
```

## Smart Crawling Example

This is the cool part - you can just tell it what you want:

```python
import asyncio
from crawl4ai_pro import Crawler4AIPro, ProConfig

async def main():
    config = ProConfig.from_env()
    config.llm.api_key = "your-openai-key"
    
    async with Crawler4AIPro(config=config) as crawler:
        results = await crawler.smart_crawl(
            start_url="https://apartments.com/new-york",
            goal="Find 2-bedroom apartments under $2500/month",
            max_pages=30
        )
        print(f"Found {len(results['raw_data'])} listings!")

asyncio.run(main())
```

## With Proxies and CAPTCHA Solving

```python
import asyncio
from crawl4ai_pro import Crawler4AIPro, ProConfig

async def main():
    config = ProConfig.from_env()
    config.captcha.capsolver_api_key = "your-key"
    config.proxy.brightdata_api_key = "your-key"
    
    async with Crawler4AIPro(config=config) as crawler:
        result = await crawler.crawl(
            "https://protected-site.com",
            use_proxy=True,
            solve_captcha=True
        )

asyncio.run(main())
```

## Configuration

You can use environment variables:

```bash
# .env file
CRAWL4AI_URL=http://localhost:11235
CAPSOLVER_API_KEY=your-key
BRIGHTDATA_API_KEY=your-key
OPENAI_API_KEY=your-key
REDIS_URL=redis://localhost:6379
```

Or configure in code:

```python
from crawl4ai_pro import ProConfig

config = ProConfig()
config.captcha.capsolver_api_key = "key"
config.proxy.rotation_strategy = "round_robin"
config.llm.model = "gpt-4o-mini"
```

## Project Structure

```
crawl4ai_pro/
├── __init__.py      # Main exports
├── client.py        # Crawler4AIPro class
├── config.py        # Configuration
├── captcha.py       # CAPTCHA solving
├── proxy.py         # Proxy management
├── agent.py         # AI crawling
├── queue.py         # Distributed queue
├── extraction.py    # Data extraction
├── vector.py        # Vector stores
├── recovery.py      # Error handling
├── export.py        # Export formats
└── examples/        # Example scripts
```

## Examples

Check out the `examples/` folder for more detailed examples:
- `basic_crawl.py` - Simple crawling
- `smart_crawl.py` - AI-powered crawling
- `real_estate_scraper.py` - Real-world scraping example

## Contributing

Found a bug or have an idea? Feel free to open an issue or PR! Check out [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## License

MIT - do whatever you want with it!

## Acknowledgments

- [Crawl4AI](https://github.com/unclecode/crawl4ai) - The awesome base crawler this wraps
- [CapSolver](https://capsolver.com) - CAPTCHA solving
- [Bright Data](https://brightdata.com) - Proxy services

---

Made with ☕ by Adel
