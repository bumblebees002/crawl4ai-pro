"""
Crawler4AI Pro - Main Client
Enterprise-grade web crawling with all advanced features
"""

import asyncio
import logging
import time
from typing import Optional, Dict, List, Any, Union, Callable
from dataclasses import dataclass, field

from .config import ProConfig
from .captcha import CaptchaSolver, CaptchaChallenge, CaptchaSolution
from .proxy import ProxyManager, ProxyProvider, BrightDataProvider, OxylabsProvider, IPRoyalProvider, SmartProxyProvider
from .agent import AgenticCrawler, CrawlGoal, OpenAILLMClient, LocalLLMClient
from .queue import DistributedQueue, CrawlJob, MemoryQueueBackend, RedisQueueBackend, JobPriority
from .extraction import DataExtractor, ExtractionSchema, ExtractionResult, VisionAnalyzer, AudioTranscriber
from .vector import RAGPipeline, OpenAIEmbedder, ChromaVectorStore, PineconeVectorStore, Document
from .recovery import ErrorRecovery, AdaptiveLearner, BlockDetector
from .export import DataExporter, ExportFormat, ExportConfig, ExportResult

logger = logging.getLogger(__name__)


@dataclass
class CrawlResult:
    """Result of a crawl operation"""
    url: str
    success: bool
    
    # Content
    html: str = ""
    cleaned_html: str = ""
    markdown: str = ""
    
    # Extracted data
    data: Dict[str, Any] = field(default_factory=dict)
    
    # Metadata
    title: str = ""
    description: str = ""
    status_code: Optional[int] = None
    
    # Links
    internal_links: List[str] = field(default_factory=list)
    external_links: List[str] = field(default_factory=list)
    
    # Media
    images: List[Dict] = field(default_factory=list)
    videos: List[Dict] = field(default_factory=list)
    
    # Timing
    crawl_time: float = 0.0
    
    # Error
    error: Optional[str] = None
    
    # Recovery info
    retries: int = 0
    proxy_used: Optional[str] = None
    captcha_solved: bool = False


class Crawler4AIPro:
    """
    Enterprise-grade web crawler with advanced features:
    - Auto-CAPTCHA solving
    - Smart proxy rotation
    - Agentic/goal-based crawling
    - Distributed queue processing
    - Multi-modal extraction
    - RAG pipeline integration
    - Adaptive error recovery
    - Multiple export formats
    """
    
    def __init__(
        self,
        config: Optional[ProConfig] = None,
        crawl4ai_url: str = "http://localhost:11235"
    ):
        """
        Initialize Crawler4AI Pro
        
        Args:
            config: ProConfig instance (or loads from env if None)
            crawl4ai_url: URL of Crawl4AI Docker instance
        """
        self.config = config or ProConfig.from_env()
        self.config.crawl4ai_url = crawl4ai_url
        
        # Core components (initialized lazily)
        self._session = None
        self._captcha_solver: Optional[CaptchaSolver] = None
        self._proxy_manager: Optional[ProxyManager] = None
        self._agent: Optional[AgenticCrawler] = None
        self._queue: Optional[DistributedQueue] = None
        self._extractor: Optional[DataExtractor] = None
        self._rag_pipeline: Optional[RAGPipeline] = None
        self._recovery: Optional[ErrorRecovery] = None
        self._exporter: Optional[DataExporter] = None
        
        # State
        self._initialized = False
        
        # Validate config
        warnings = self.config.validate()
        for warning in warnings:
            logger.warning(f"Config warning: {warning}")
    
    async def __aenter__(self):
        await self.initialize()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
    
    async def initialize(self):
        """Initialize all components"""
        if self._initialized:
            return
        
        import aiohttp
        self._session = aiohttp.ClientSession()
        
        # Initialize CAPTCHA solver
        if any([
            self.config.captcha.capsolver_api_key,
            self.config.captcha.twocaptcha_api_key,
            self.config.captcha.anticaptcha_api_key
        ]):
            self._captcha_solver = CaptchaSolver(
                capsolver_key=self.config.captcha.capsolver_api_key,
                twocaptcha_key=self.config.captcha.twocaptcha_api_key,
                anticaptcha_key=self.config.captcha.anticaptcha_api_key,
                preferred_solver=self.config.captcha.preferred_solver
            )
            await self._captcha_solver.__aenter__()
            logger.info("CAPTCHA solver initialized")
        
        # Initialize proxy manager
        self._proxy_manager = ProxyManager(
            health_check_url=self.config.proxy.health_check_url,
            health_check_interval=self.config.proxy.health_check_interval,
            ban_threshold=self.config.proxy.ban_threshold,
            ban_duration=self.config.proxy.ban_duration,
            preferred_countries=self.config.proxy.preferred_countries
        )
        
        # Add proxy providers
        if self.config.proxy.brightdata_api_key:
            self._proxy_manager.add_provider(
                ProxyProvider.BRIGHTDATA,
                BrightDataProvider(
                    self.config.proxy.brightdata_api_key,
                    self.config.proxy.brightdata_zone or "residential"
                )
            )
        
        if self.config.proxy.oxylabs_username:
            self._proxy_manager.add_provider(
                ProxyProvider.OXYLABS,
                OxylabsProvider(
                    self.config.proxy.oxylabs_username,
                    self.config.proxy.oxylabs_password or ""
                )
            )
        
        if self.config.proxy.iproyal_api_key:
            self._proxy_manager.add_provider(
                ProxyProvider.IPROYAL,
                IPRoyalProvider(self.config.proxy.iproyal_api_key)
            )
        
        if self.config.proxy.smartproxy_username:
            self._proxy_manager.add_provider(
                ProxyProvider.SMARTPROXY,
                SmartProxyProvider(
                    self.config.proxy.smartproxy_username,
                    self.config.proxy.smartproxy_password or ""
                )
            )
        
        if self.config.proxy.custom_proxies:
            self._proxy_manager.add_custom_proxies(self.config.proxy.custom_proxies)
        
        await self._proxy_manager.__aenter__()
        await self._proxy_manager.initialize()
        logger.info(f"Proxy manager initialized with {len(self._proxy_manager.proxies)} proxies")
        
        # Initialize adaptive learner and error recovery
        learner = AdaptiveLearner(rules_file=self.config.recovery.rules_file)
        self._recovery = ErrorRecovery(
            learner=learner,
            max_retries=self.config.recovery.max_retries,
            base_delay=self.config.recovery.retry_delay,
            backoff_factor=self.config.recovery.retry_backoff,
            proxy_manager=self._proxy_manager,
            captcha_solver=self._captcha_solver
        )
        
        # Initialize data extractor
        vision_analyzer = None
        audio_transcriber = None
        
        if self.config.extraction.use_vision_llm and self.config.llm.api_key:
            vision_analyzer = VisionAnalyzer(
                api_key=self.config.llm.api_key,
                model=self.config.extraction.vision_model,
                base_url=self.config.llm.base_url
            )
        
        if self.config.extraction.transcribe_media and self.config.llm.api_key:
            audio_transcriber = AudioTranscriber(
                api_key=self.config.llm.api_key,
                model=self.config.extraction.transcription_model,
                base_url=self.config.llm.base_url
            )
        
        self._extractor = DataExtractor(
            crawl4ai_url=self.config.crawl4ai_url,
            vision_analyzer=vision_analyzer,
            audio_transcriber=audio_transcriber,
            download_media=self.config.extraction.download_images or self.config.extraction.download_videos,
            media_output_dir=self.config.extraction.media_output_dir
        )
        await self._extractor.__aenter__()
        
        # Initialize exporter
        self._exporter = DataExporter()
        await self._exporter.__aenter__()
        
        self._initialized = True
        logger.info("Crawler4AI Pro initialized successfully")
    
    async def close(self):
        """Close all components"""
        if self._session:
            await self._session.close()
        
        if self._captcha_solver:
            await self._captcha_solver.__aexit__(None, None, None)
        
        if self._proxy_manager:
            await self._proxy_manager.__aexit__(None, None, None)
        
        if self._extractor:
            await self._extractor.__aexit__(None, None, None)
        
        if self._exporter:
            await self._exporter.__aexit__(None, None, None)
        
        if self._agent:
            await self._agent.__aexit__(None, None, None)
        
        self._initialized = False
        logger.info("Crawler4AI Pro closed")
    
    # ==================== Core Crawling ====================
    
    async def crawl(
        self,
        url: str,
        use_proxy: bool = True,
        solve_captcha: bool = True,
        extract_data: bool = True,
        schema: Optional[ExtractionSchema] = None,
        **kwargs
    ) -> CrawlResult:
        """
        Crawl a single URL with all pro features
        
        Args:
            url: URL to crawl
            use_proxy: Use proxy rotation
            solve_captcha: Auto-solve CAPTCHAs
            extract_data: Extract structured data
            schema: Optional extraction schema
            **kwargs: Additional crawl options
        
        Returns:
            CrawlResult with all extracted data
        """
        if not self._initialized:
            await self.initialize()
        
        start_time = time.time()
        result = CrawlResult(url=url, success=False)
        
        async def do_crawl(url: str, headers: Dict = None, proxy: str = None, **kw):
            """Inner crawl function for recovery wrapper"""
            crawl_config = {
                "urls": [url],
                "priority": 10,
            }
            
            if headers:
                crawl_config["browser_config"] = {
                    "type": "BrowserConfig",
                    "params": {"headers": headers}
                }
            
            if proxy:
                if "browser_config" not in crawl_config:
                    crawl_config["browser_config"] = {"type": "BrowserConfig", "params": {}}
                crawl_config["browser_config"]["params"]["proxy"] = proxy
            
            async with self._session.post(
                f"{self.config.crawl4ai_url}/crawl",
                json=crawl_config,
                headers={"Content-Type": "application/json"}
            ) as response:
                data = await response.json()
                
                if data.get("success") and data.get("results"):
                    return data["results"][0]
                return None
        
        # Execute with recovery
        success, crawl_data, error = await self._recovery.execute_with_recovery(
            do_crawl, url, **kwargs
        )
        
        if not success or not crawl_data:
            result.error = error or "Crawl failed"
            result.crawl_time = time.time() - start_time
            return result
        
        # Populate result
        result.success = True
        result.html = crawl_data.get("html", "")
        result.cleaned_html = crawl_data.get("cleaned_html", "")
        result.markdown = crawl_data.get("markdown", {}).get("raw_markdown", "")
        result.status_code = crawl_data.get("status_code")
        
        # Metadata
        metadata = crawl_data.get("metadata", {})
        result.title = metadata.get("title", "")
        result.description = metadata.get("description", "")
        
        # Links
        links = crawl_data.get("links", {})
        result.internal_links = [
            l.get("href") if isinstance(l, dict) else l
            for l in links.get("internal", [])
        ]
        result.external_links = [
            l.get("href") if isinstance(l, dict) else l
            for l in links.get("external", [])
        ]
        
        # Media
        media = crawl_data.get("media", {})
        result.images = media.get("images", [])
        result.videos = media.get("videos", [])
        
        # Extract structured data if requested
        if extract_data and schema:
            extraction = await self._extractor.extract(
                url,
                schema=schema,
                extract_images=self.config.extraction.extract_images,
                extract_videos=False,
                analyze_images=self.config.extraction.use_vision_llm
            )
            result.data = extraction.structured_data
        
        result.crawl_time = time.time() - start_time
        return result
    
    async def crawl_many(
        self,
        urls: List[str],
        concurrency: int = 5,
        **kwargs
    ) -> List[CrawlResult]:
        """
        Crawl multiple URLs concurrently
        
        Args:
            urls: List of URLs to crawl
            concurrency: Max concurrent requests
            **kwargs: Options passed to crawl()
        
        Returns:
            List of CrawlResults
        """
        semaphore = asyncio.Semaphore(concurrency)
        
        async def crawl_with_semaphore(url: str) -> CrawlResult:
            async with semaphore:
                return await self.crawl(url, **kwargs)
        
        tasks = [crawl_with_semaphore(url) for url in urls]
        return await asyncio.gather(*tasks)
    
    # ==================== Agentic Crawling ====================
    
    async def smart_crawl(
        self,
        start_url: str,
        goal: str,
        max_pages: int = 50,
        max_depth: int = 5,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Intelligent goal-directed crawling using LLM
        
        Args:
            start_url: Starting URL
            goal: Natural language goal/question
            max_pages: Maximum pages to crawl
            max_depth: Maximum link depth
            **kwargs: Additional goal options
        
        Returns:
            Dictionary with synthesized results
        """
        if not self._initialized:
            await self.initialize()
        
        # Initialize LLM client
        if self.config.llm.provider == "local":
            llm_client = LocalLLMClient(
                model=self.config.llm.local_model_name,
                base_url="http://localhost:11434"
            )
        else:
            if not self.config.llm.api_key:
                raise ValueError("LLM API key required for smart crawling")
            
            llm_client = OpenAILLMClient(
                api_key=self.config.llm.api_key,
                model=self.config.llm.model,
                base_url=self.config.llm.base_url,
                temperature=self.config.llm.temperature
            )
        
        # Create agent
        self._agent = AgenticCrawler(
            crawl4ai_url=self.config.crawl4ai_url,
            llm_client=llm_client
        )
        await self._agent.__aenter__()
        
        # Create goal
        crawl_goal = CrawlGoal(
            query=goal,
            max_pages=max_pages,
            max_depth=max_depth,
            **kwargs
        )
        
        # Execute crawl
        return await self._agent.crawl(start_url, crawl_goal)
    
    async def ask(self, url: str, question: str) -> Dict[str, Any]:
        """
        Quick single-page question answering
        
        Args:
            url: URL to analyze
            question: Question to answer
        
        Returns:
            Answer dictionary
        """
        if not self._initialized:
            await self.initialize()
        
        # Use Crawl4AI's LLM endpoint
        async with self._session.post(
            f"{self.config.crawl4ai_url}/md",
            json={
                "url": url,
                "f": "llm",
                "q": question
            },
            headers={"Content-Type": "application/json"}
        ) as response:
            data = await response.json()
            
            return {
                "url": url,
                "question": question,
                "answer": data.get("markdown", ""),
                "success": data.get("success", False)
            }
    
    # ==================== Queue Processing ====================
    
    async def submit_job(
        self,
        urls: List[str],
        priority: JobPriority = JobPriority.NORMAL,
        config: Optional[Dict] = None
    ) -> str:
        """
        Submit a crawl job to the queue
        
        Args:
            urls: URLs to crawl
            priority: Job priority
            config: Additional job configuration
        
        Returns:
            Job ID
        """
        if not self._queue:
            # Initialize queue
            if self.config.queue.backend == "redis":
                backend = RedisQueueBackend(
                    redis_url=self.config.queue.redis_url,
                    db=self.config.queue.redis_db,
                    prefix=self.config.queue.redis_prefix
                )
            else:
                backend = MemoryQueueBackend()
            
            self._queue = DistributedQueue(
                backend=backend,
                max_workers=self.config.queue.max_workers,
                job_timeout=self.config.queue.job_timeout
            )
            
            # Set crawl function
            self._queue.set_crawl_function(self._process_job)
        
        return await self._queue.submit(urls, config, priority)
    
    async def _process_job(self, job: CrawlJob) -> List[Dict]:
        """Process a crawl job"""
        results = []
        for url in job.urls:
            result = await self.crawl(url, **job.config)
            results.append({
                "url": url,
                "success": result.success,
                "title": result.title,
                "markdown": result.markdown,
                "data": result.data,
                "error": result.error
            })
        return results
    
    async def get_job_status(self, job_id: str) -> Optional[Dict]:
        """Get status of a queued job"""
        if not self._queue:
            return None
        return await self._queue.get_job_status(job_id)
    
    async def start_workers(self, num_workers: int = 5):
        """Start queue workers"""
        if not self._queue:
            raise ValueError("No jobs submitted yet")
        await self._queue.start_workers(num_workers)
    
    async def stop_workers(self):
        """Stop queue workers"""
        if self._queue:
            await self._queue.stop_workers()
    
    # ==================== Data Extraction ====================
    
    async def extract(
        self,
        url: str,
        schema: Optional[ExtractionSchema] = None,
        llm_prompt: Optional[str] = None,
        **kwargs
    ) -> ExtractionResult:
        """
        Extract structured data from a URL
        
        Args:
            url: URL to extract from
            schema: Extraction schema
            llm_prompt: LLM extraction prompt
            **kwargs: Additional extraction options
        
        Returns:
            ExtractionResult
        """
        if not self._initialized:
            await self.initialize()
        
        return await self._extractor.extract(
            url,
            schema=schema,
            llm_extraction=llm_prompt,
            **kwargs
        )
    
    # ==================== RAG Pipeline ====================
    
    async def ingest_to_vector_store(
        self,
        urls: List[str],
        collection_name: str = "crawl4ai_pro"
    ) -> int:
        """
        Crawl URLs and ingest into vector store for RAG
        
        Args:
            urls: URLs to crawl and ingest
            collection_name: Vector store collection name
        
        Returns:
            Number of chunks ingested
        """
        if not self._initialized:
            await self.initialize()
        
        # Initialize RAG pipeline if needed
        if not self._rag_pipeline:
            if not self.config.llm.api_key:
                raise ValueError("LLM API key required for embeddings")
            
            embedder = OpenAIEmbedder(
                api_key=self.config.llm.api_key,
                model=self.config.vector.embedding_model,
                base_url=self.config.llm.base_url
            )
            
            if self.config.vector.provider == "pinecone":
                if not self.config.vector.pinecone_api_key:
                    raise ValueError("Pinecone API key required")
                vector_store = PineconeVectorStore(
                    api_key=self.config.vector.pinecone_api_key,
                    environment=self.config.vector.pinecone_environment or "",
                    index_name=self.config.vector.pinecone_index,
                    dimension=embedder.get_dimension()
                )
            else:
                vector_store = ChromaVectorStore(
                    collection_name=collection_name,
                    persist_directory=self.config.vector.chroma_persist_dir
                )
            
            self._rag_pipeline = RAGPipeline(
                embedder=embedder,
                vector_store=vector_store
            )
        
        # Crawl and ingest
        total_chunks = 0
        for url in urls:
            result = await self.crawl(url)
            if result.success and result.markdown:
                doc = Document.from_crawl_result(
                    url=url,
                    content=result.markdown,
                    title=result.title
                )
                chunks = await self._rag_pipeline.ingest_document(doc)
                total_chunks += chunks
        
        return total_chunks
    
    async def search_vector_store(
        self,
        query: str,
        top_k: int = 10
    ) -> List[Dict]:
        """
        Search the vector store
        
        Args:
            query: Search query
            top_k: Number of results
        
        Returns:
            List of search results
        """
        if not self._rag_pipeline:
            raise ValueError("Vector store not initialized. Call ingest_to_vector_store first.")
        
        results = await self._rag_pipeline.search(query, top_k)
        return [
            {
                "id": r.id,
                "content": r.content,
                "score": r.score,
                "metadata": r.metadata
            }
            for r in results
        ]
    
    # ==================== Export ====================
    
    async def export(
        self,
        data: List[Dict],
        format: ExportFormat = ExportFormat.JSON,
        output_path: Optional[str] = None,
        **kwargs
    ) -> ExportResult:
        """
        Export data to various formats
        
        Args:
            data: Data to export
            format: Export format
            output_path: Output file path
            **kwargs: Format-specific options
        
        Returns:
            ExportResult
        """
        if not self._initialized:
            await self.initialize()
        
        return await self._exporter.export(data, format, output_path, **kwargs)
    
    async def send_to_webhook(
        self,
        data: List[Dict],
        webhook_url: str,
        **kwargs
    ) -> ExportResult:
        """
        Send data to a webhook
        
        Args:
            data: Data to send
            webhook_url: Webhook URL
            **kwargs: Additional options
        
        Returns:
            ExportResult
        """
        if not self._initialized:
            await self.initialize()
        
        return await self._exporter.send_to_webhook(data, webhook_url, **kwargs)
    
    # ==================== Utilities ====================
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of Crawl4AI and all components"""
        health = {
            "crawl4ai": False,
            "captcha_solver": False,
            "proxy_manager": False,
            "timestamp": time.time()
        }
        
        # Check Crawl4AI
        try:
            async with self._session.get(
                f"{self.config.crawl4ai_url}/health"
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    health["crawl4ai"] = data.get("status") == "ok"
                    health["crawl4ai_version"] = data.get("version")
        except Exception as e:
            health["crawl4ai_error"] = str(e)
        
        # Check CAPTCHA solver
        if self._captcha_solver:
            try:
                balances = await self._captcha_solver.get_balances()
                health["captcha_solver"] = True
                health["captcha_balances"] = balances
            except Exception as e:
                health["captcha_error"] = str(e)
        
        # Check proxy manager
        if self._proxy_manager:
            health["proxy_manager"] = True
            health["proxy_stats"] = self._proxy_manager.get_stats()
        
        return health
    
    def get_stats(self) -> Dict[str, Any]:
        """Get crawler statistics"""
        stats = {
            "initialized": self._initialized,
            "config": {
                "crawl4ai_url": self.config.crawl4ai_url,
                "captcha_enabled": self._captcha_solver is not None,
                "proxy_enabled": self._proxy_manager is not None and len(self._proxy_manager.proxies) > 0,
            }
        }
        
        if self._proxy_manager:
            stats["proxies"] = self._proxy_manager.get_stats()
        
        if self._recovery and self._recovery.learner:
            stats["learned_domains"] = len(self._recovery.learner.domain_rules)
        
        return stats