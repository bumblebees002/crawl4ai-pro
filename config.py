"""
Configuration management for Crawler4AI Pro
"""

import os
import json
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Any
from pathlib import Path
from enum import Enum


class LogLevel(Enum):
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class CaptchaConfig:
    """CAPTCHA solver configuration"""
    # CapSolver
    capsolver_api_key: Optional[str] = None
    
    # 2Captcha
    twocaptcha_api_key: Optional[str] = None
    
    # Anti-Captcha
    anticaptcha_api_key: Optional[str] = None
    
    # General settings
    preferred_solver: str = "capsolver"  # capsolver, twocaptcha, anticaptcha
    auto_detect: bool = True  # Auto-detect CAPTCHA type
    max_solve_time: int = 120  # Max seconds to wait for solve
    retry_on_fail: bool = True
    max_retries: int = 3


@dataclass
class ProxyConfig:
    """Proxy management configuration"""
    # Provider API keys
    brightdata_api_key: Optional[str] = None
    brightdata_zone: Optional[str] = None
    
    oxylabs_username: Optional[str] = None
    oxylabs_password: Optional[str] = None
    
    iproyal_api_key: Optional[str] = None
    
    smartproxy_username: Optional[str] = None
    smartproxy_password: Optional[str] = None
    
    # Custom proxy list
    custom_proxies: List[str] = field(default_factory=list)
    
    # Rotation settings
    rotation_strategy: str = "round_robin"  # round_robin, random, least_used, geo_based
    rotation_interval: int = 10  # Rotate every N requests
    
    # Health check
    health_check_url: str = "https://httpbin.org/ip"
    health_check_interval: int = 60  # Seconds
    ban_threshold: int = 3  # Ban proxy after N failures
    ban_duration: int = 300  # Ban duration in seconds
    
    # Geo targeting
    preferred_countries: List[str] = field(default_factory=list)


@dataclass
class LLMConfig:
    """LLM configuration for agentic crawling"""
    provider: str = "openai"  # openai, anthropic, local
    model: str = "gpt-4o-mini"
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    
    # Local LLM settings (Ollama, llama.cpp)
    local_model_path: Optional[str] = None
    local_model_name: str = "llama3.2"
    
    # Generation settings
    temperature: float = 0.7
    max_tokens: int = 4096
    
    # Cost control
    max_cost_per_crawl: float = 1.0  # USD
    cache_responses: bool = True


@dataclass
class QueueConfig:
    """Distributed queue configuration"""
    backend: str = "memory"  # memory, redis, rabbitmq
    
    # Redis settings
    redis_url: str = "redis://localhost:6379"
    redis_db: int = 0
    redis_prefix: str = "crawl4ai_pro:"
    
    # RabbitMQ settings
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    rabbitmq_queue: str = "crawl4ai_jobs"
    
    # Worker settings
    max_workers: int = 5
    job_timeout: int = 300  # Seconds
    retry_failed: bool = True
    max_job_retries: int = 3


@dataclass
class ExtractionConfig:
    """Data extraction configuration"""
    # Default extraction settings
    extract_images: bool = True
    extract_links: bool = True
    extract_metadata: bool = True
    extract_structured_data: bool = True  # JSON-LD, microdata
    
    # Media extraction
    download_images: bool = False
    download_videos: bool = False
    download_pdfs: bool = False
    media_output_dir: str = "./media"
    
    # Vision LLM for image analysis
    use_vision_llm: bool = False
    vision_model: str = "gpt-4o"
    
    # Audio/Video transcription
    transcribe_media: bool = False
    transcription_model: str = "whisper-1"


@dataclass
class VectorConfig:
    """Vector store / RAG configuration"""
    enabled: bool = False
    provider: str = "chroma"  # chroma, pinecone, weaviate, qdrant
    
    # Chroma settings
    chroma_persist_dir: str = "./chroma_db"
    
    # Pinecone settings
    pinecone_api_key: Optional[str] = None
    pinecone_environment: Optional[str] = None
    pinecone_index: str = "crawl4ai-pro"
    
    # Weaviate settings
    weaviate_url: str = "http://localhost:8080"
    weaviate_api_key: Optional[str] = None
    
    # Qdrant settings
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: Optional[str] = None
    
    # Embedding settings
    embedding_model: str = "text-embedding-3-small"
    embedding_provider: str = "openai"
    chunk_size: int = 1000
    chunk_overlap: int = 200


@dataclass
class RecoveryConfig:
    """Error recovery and adaptive learning configuration"""
    # Retry settings
    max_retries: int = 3
    retry_delay: float = 1.0
    retry_backoff: float = 2.0  # Exponential backoff multiplier
    
    # Adaptive learning
    learn_from_failures: bool = True
    rules_file: str = "./crawl_rules.json"
    
    # Block detection
    detect_blocks: bool = True
    block_indicators: List[str] = field(default_factory=lambda: [
        "access denied",
        "blocked",
        "captcha",
        "rate limit",
        "too many requests",
        "forbidden",
        "cloudflare",
        "please verify",
    ])
    
    # Recovery strategies
    on_block_rotate_proxy: bool = True
    on_block_solve_captcha: bool = True
    on_block_change_headers: bool = True
    on_block_add_delay: bool = True


@dataclass
class BrowserConfig:
    """Browser configuration for stealth"""
    headless: bool = True
    
    # Stealth settings
    stealth_mode: bool = True
    disable_webdriver_flag: bool = True
    randomize_fingerprint: bool = True
    
    # User agent rotation
    rotate_user_agent: bool = True
    user_agent_type: str = "desktop"  # desktop, mobile, tablet
    
    # Viewport
    viewport_width: int = 1920
    viewport_height: int = 1080
    randomize_viewport: bool = True
    
    # Timing
    min_delay: float = 0.5
    max_delay: float = 2.0
    page_load_timeout: int = 30
    
    # JavaScript
    execute_js: bool = True
    wait_for_js: bool = True
    js_wait_time: float = 2.0


@dataclass
class ProConfig:
    """Main configuration for Crawler4AI Pro"""
    # Crawl4AI Docker endpoint
    crawl4ai_url: str = "http://localhost:11235"
    
    # Sub-configurations
    captcha: CaptchaConfig = field(default_factory=CaptchaConfig)
    proxy: ProxyConfig = field(default_factory=ProxyConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    queue: QueueConfig = field(default_factory=QueueConfig)
    extraction: ExtractionConfig = field(default_factory=ExtractionConfig)
    vector: VectorConfig = field(default_factory=VectorConfig)
    recovery: RecoveryConfig = field(default_factory=RecoveryConfig)
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    
    # General settings
    log_level: LogLevel = LogLevel.INFO
    log_file: Optional[str] = None
    data_dir: str = "./crawl4ai_data"
    
    # Rate limiting
    requests_per_second: float = 2.0
    requests_per_domain: float = 1.0
    concurrent_requests: int = 5
    
    @classmethod
    def from_env(cls, env_file: str = None) -> "ProConfig":
        """Load configuration from environment variables and .env file"""
        # Try to load from .env file
        try:
            from dotenv import load_dotenv
            if env_file:
                load_dotenv(env_file)
            else:
                # Try common locations
                for path in [".env", "crawl4ai_pro/.env", "../.env"]:
                    if os.path.exists(path):
                        load_dotenv(path)
                        break
        except ImportError:
            pass  # python-dotenv not installed
        
        config = cls()
        
        # Crawl4AI URL
        config.crawl4ai_url = os.getenv("CRAWL4AI_URL", config.crawl4ai_url)
        
        # CAPTCHA keys
        config.captcha.capsolver_api_key = os.getenv("CAPSOLVER_API_KEY")
        config.captcha.twocaptcha_api_key = os.getenv("TWOCAPTCHA_API_KEY")
        config.captcha.anticaptcha_api_key = os.getenv("ANTICAPTCHA_API_KEY")
        
        # Proxy keys
        config.proxy.brightdata_api_key = os.getenv("BRIGHTDATA_API_KEY")
        config.proxy.brightdata_zone = os.getenv("BRIGHTDATA_ZONE")
        config.proxy.oxylabs_username = os.getenv("OXYLABS_USERNAME")
        config.proxy.oxylabs_password = os.getenv("OXYLABS_PASSWORD")
        config.proxy.iproyal_api_key = os.getenv("IPROYAL_API_KEY")
        config.proxy.smartproxy_username = os.getenv("SMARTPROXY_USERNAME")
        config.proxy.smartproxy_password = os.getenv("SMARTPROXY_PASSWORD")
        
        # LLM keys
        config.llm.api_key = os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY")
        config.llm.base_url = os.getenv("LLM_BASE_URL") or config.llm.base_url
        
        # LLM model from env
        if os.getenv("LLM_MODEL"):
            config.llm.model = os.getenv("LLM_MODEL")
        
        # Vector store keys
        config.vector.pinecone_api_key = os.getenv("PINECONE_API_KEY")
        config.vector.pinecone_environment = os.getenv("PINECONE_ENVIRONMENT")
        config.vector.weaviate_api_key = os.getenv("WEAVIATE_API_KEY")
        config.vector.qdrant_api_key = os.getenv("QDRANT_API_KEY")
        
        # Queue settings
        config.queue.redis_url = os.getenv("REDIS_URL", config.queue.redis_url)
        config.queue.rabbitmq_url = os.getenv("RABBITMQ_URL", config.queue.rabbitmq_url)
        
        return config
    
    @classmethod
    def from_file(cls, path: str) -> "ProConfig":
        """Load configuration from JSON file"""
        with open(path, "r") as f:
            data = json.load(f)
        return cls.from_dict(data)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProConfig":
        """Create configuration from dictionary"""
        config = cls()
        
        # Update main settings
        if "crawl4ai_url" in data:
            config.crawl4ai_url = data["crawl4ai_url"]
        if "log_level" in data:
            config.log_level = LogLevel(data["log_level"])
        if "log_file" in data:
            config.log_file = data["log_file"]
        if "data_dir" in data:
            config.data_dir = data["data_dir"]
        if "requests_per_second" in data:
            config.requests_per_second = data["requests_per_second"]
        if "concurrent_requests" in data:
            config.concurrent_requests = data["concurrent_requests"]
        
        # Update sub-configurations
        if "captcha" in data:
            for key, value in data["captcha"].items():
                if hasattr(config.captcha, key):
                    setattr(config.captcha, key, value)
        
        if "proxy" in data:
            for key, value in data["proxy"].items():
                if hasattr(config.proxy, key):
                    setattr(config.proxy, key, value)
        
        if "llm" in data:
            for key, value in data["llm"].items():
                if hasattr(config.llm, key):
                    setattr(config.llm, key, value)
        
        if "queue" in data:
            for key, value in data["queue"].items():
                if hasattr(config.queue, key):
                    setattr(config.queue, key, value)
        
        if "extraction" in data:
            for key, value in data["extraction"].items():
                if hasattr(config.extraction, key):
                    setattr(config.extraction, key, value)
        
        if "vector" in data:
            for key, value in data["vector"].items():
                if hasattr(config.vector, key):
                    setattr(config.vector, key, value)
        
        if "recovery" in data:
            for key, value in data["recovery"].items():
                if hasattr(config.recovery, key):
                    setattr(config.recovery, key, value)
        
        if "browser" in data:
            for key, value in data["browser"].items():
                if hasattr(config.browser, key):
                    setattr(config.browser, key, value)
        
        return config
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary"""
        import dataclasses
        
        def convert(obj):
            if dataclasses.is_dataclass(obj):
                return {k: convert(v) for k, v in dataclasses.asdict(obj).items()}
            elif isinstance(obj, Enum):
                return obj.value
            elif isinstance(obj, Path):
                return str(obj)
            return obj
        
        return convert(self)
    
    def save(self, path: str):
        """Save configuration to JSON file"""
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
    
    def validate(self) -> List[str]:
        """Validate configuration and return list of warnings"""
        warnings = []
        
        # Check CAPTCHA configuration
        if self.captcha.auto_detect:
            has_solver = any([
                self.captcha.capsolver_api_key,
                self.captcha.twocaptcha_api_key,
                self.captcha.anticaptcha_api_key,
            ])
            if not has_solver:
                warnings.append("CAPTCHA auto-detect enabled but no solver API keys configured")
        
        # Check proxy configuration
        has_proxy = any([
            self.proxy.brightdata_api_key,
            self.proxy.oxylabs_username,
            self.proxy.iproyal_api_key,
            self.proxy.smartproxy_username,
            self.proxy.custom_proxies,
        ])
        if not has_proxy:
            warnings.append("No proxy providers configured - may face IP blocks")
        
        # Check LLM configuration
        if not self.llm.api_key and self.llm.provider != "local":
            warnings.append("No LLM API key configured - agentic crawling will be limited")
        
        # Check vector store configuration
        if self.vector.enabled:
            if self.vector.provider == "pinecone" and not self.vector.pinecone_api_key:
                warnings.append("Pinecone enabled but no API key configured")
            if self.vector.provider == "weaviate" and not self.vector.weaviate_api_key:
                warnings.append("Weaviate enabled but no API key configured")
        
        return warnings