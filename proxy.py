"""
Smart Proxy Management & Rotation Pool
Supports: Bright Data, Oxylabs, IPRoyal, SmartProxy, Custom proxies
Features: Auto-rotation, health checks, geo-targeting, ban detection
"""

import asyncio
import aiohttp
import random
import time
import logging
from enum import Enum
from typing import Optional, Dict, List, Any, Set
from dataclasses import dataclass, field
from collections import defaultdict
from abc import ABC, abstractmethod
import hashlib

logger = logging.getLogger(__name__)


class ProxyProvider(Enum):
    """Supported proxy providers"""
    BRIGHTDATA = "brightdata"
    OXYLABS = "oxylabs"
    IPROYAL = "iproyal"
    SMARTPROXY = "smartproxy"
    CUSTOM = "custom"


class ProxyType(Enum):
    """Proxy types"""
    DATACENTER = "datacenter"
    RESIDENTIAL = "residential"
    MOBILE = "mobile"
    ISP = "isp"


class RotationStrategy(Enum):
    """Proxy rotation strategies"""
    ROUND_ROBIN = "round_robin"
    RANDOM = "random"
    LEAST_USED = "least_used"
    LEAST_FAILED = "least_failed"
    GEO_BASED = "geo_based"
    STICKY_SESSION = "sticky_session"


@dataclass
class ProxyInfo:
    """Information about a proxy"""
    url: str
    provider: ProxyProvider
    proxy_type: ProxyType = ProxyType.DATACENTER
    country: Optional[str] = None
    city: Optional[str] = None
    
    # Statistics
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_response_time: float = 0.0
    last_used: float = 0.0
    last_success: float = 0.0
    last_failure: float = 0.0
    
    # Ban tracking
    is_banned: bool = False
    ban_until: float = 0.0
    consecutive_failures: int = 0
    
    @property
    def success_rate(self) -> float:
        if self.total_requests == 0:
            return 1.0
        return self.successful_requests / self.total_requests
    
    @property
    def avg_response_time(self) -> float:
        if self.successful_requests == 0:
            return float('inf')
        return self.total_response_time / self.successful_requests
    
    @property
    def id(self) -> str:
        return hashlib.md5(self.url.encode()).hexdigest()[:12]


@dataclass
class ProxySession:
    """Sticky session for a domain"""
    domain: str
    proxy: ProxyInfo
    created_at: float = field(default_factory=time.time)
    request_count: int = 0
    max_requests: int = 100
    ttl: int = 3600  # 1 hour
    
    @property
    def is_expired(self) -> bool:
        return (
            time.time() - self.created_at > self.ttl or
            self.request_count >= self.max_requests
        )


class BaseProxyProvider(ABC):
    """Base class for proxy providers"""
    
    @abstractmethod
    async def get_proxies(self) -> List[ProxyInfo]:
        """Get list of available proxies"""
        pass
    
    @abstractmethod
    def build_proxy_url(self, **kwargs) -> str:
        """Build proxy URL with options"""
        pass


class BrightDataProvider(BaseProxyProvider):
    """Bright Data (formerly Luminati) proxy provider"""
    
    def __init__(
        self,
        api_key: str,
        zone: str = "residential",
        country: Optional[str] = None
    ):
        self.api_key = api_key
        self.zone = zone
        self.country = country
    
    async def get_proxies(self) -> List[ProxyInfo]:
        """Get Bright Data proxy endpoints"""
        proxies = []
        
        # Bright Data uses zone-based proxies
        base_url = f"http://brd-customer-{self.api_key}-zone-{self.zone}"
        
        if self.country:
            base_url += f"-country-{self.country}"
        
        base_url += "@brd.superproxy.io:22225"
        
        proxies.append(ProxyInfo(
            url=base_url,
            provider=ProxyProvider.BRIGHTDATA,
            proxy_type=ProxyType.RESIDENTIAL if "residential" in self.zone else ProxyType.DATACENTER,
            country=self.country
        ))
        
        return proxies
    
    def build_proxy_url(
        self,
        country: Optional[str] = None,
        city: Optional[str] = None,
        session_id: Optional[str] = None,
        **kwargs
    ) -> str:
        """Build Bright Data proxy URL with options"""
        url = f"http://brd-customer-{self.api_key}-zone-{self.zone}"
        
        if country:
            url += f"-country-{country}"
        if city:
            url += f"-city-{city}"
        if session_id:
            url += f"-session-{session_id}"
        
        url += "@brd.superproxy.io:22225"
        return url


class OxylabsProvider(BaseProxyProvider):
    """Oxylabs proxy provider"""
    
    def __init__(
        self,
        username: str,
        password: str,
        proxy_type: str = "residential"
    ):
        self.username = username
        self.password = password
        self.proxy_type = proxy_type
    
    async def get_proxies(self) -> List[ProxyInfo]:
        """Get Oxylabs proxy endpoints"""
        proxies = []
        
        if self.proxy_type == "residential":
            host = "pr.oxylabs.io"
            port = 7777
        elif self.proxy_type == "datacenter":
            host = "dc.pr.oxylabs.io"
            port = 10000
        else:
            host = "realtime.oxylabs.io"
            port = 60000
        
        url = f"http://{self.username}:{self.password}@{host}:{port}"
        
        proxies.append(ProxyInfo(
            url=url,
            provider=ProxyProvider.OXYLABS,
            proxy_type=ProxyType.RESIDENTIAL if self.proxy_type == "residential" else ProxyType.DATACENTER
        ))
        
        return proxies
    
    def build_proxy_url(
        self,
        country: Optional[str] = None,
        city: Optional[str] = None,
        session_id: Optional[str] = None,
        **kwargs
    ) -> str:
        """Build Oxylabs proxy URL with options"""
        username = self.username
        
        if country:
            username += f"-country-{country}"
        if city:
            username += f"-city-{city}"
        if session_id:
            username += f"-sessid-{session_id}"
        
        if self.proxy_type == "residential":
            return f"http://{username}:{self.password}@pr.oxylabs.io:7777"
        else:
            return f"http://{username}:{self.password}@dc.pr.oxylabs.io:10000"


class IPRoyalProvider(BaseProxyProvider):
    """IPRoyal proxy provider"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
    
    async def get_proxies(self) -> List[ProxyInfo]:
        """Get IPRoyal proxy endpoints"""
        proxies = []
        
        # IPRoyal residential proxy
        url = f"http://{self.api_key}@geo.iproyal.com:12321"
        
        proxies.append(ProxyInfo(
            url=url,
            provider=ProxyProvider.IPROYAL,
            proxy_type=ProxyType.RESIDENTIAL
        ))
        
        return proxies
    
    def build_proxy_url(
        self,
        country: Optional[str] = None,
        session_id: Optional[str] = None,
        **kwargs
    ) -> str:
        """Build IPRoyal proxy URL with options"""
        username = self.api_key
        
        if country:
            username += f"_country-{country}"
        if session_id:
            username += f"_session-{session_id}"
        
        return f"http://{username}@geo.iproyal.com:12321"


class SmartProxyProvider(BaseProxyProvider):
    """SmartProxy provider"""
    
    def __init__(self, username: str, password: str):
        self.username = username
        self.password = password
    
    async def get_proxies(self) -> List[ProxyInfo]:
        """Get SmartProxy endpoints"""
        proxies = []
        
        url = f"http://{self.username}:{self.password}@gate.smartproxy.com:7000"
        
        proxies.append(ProxyInfo(
            url=url,
            provider=ProxyProvider.SMARTPROXY,
            proxy_type=ProxyType.RESIDENTIAL
        ))
        
        return proxies
    
    def build_proxy_url(
        self,
        country: Optional[str] = None,
        city: Optional[str] = None,
        session_id: Optional[str] = None,
        **kwargs
    ) -> str:
        """Build SmartProxy URL with options"""
        username = self.username
        
        if country:
            username += f"-country-{country}"
        if city:
            username += f"-city-{city}"
        if session_id:
            username += f"-session-{session_id}"
        
        return f"http://{username}:{self.password}@gate.smartproxy.com:7000"


class ProxyManager:
    """
    Smart proxy management with rotation, health checks, and ban detection
    """
    
    def __init__(
        self,
        rotation_strategy: RotationStrategy = RotationStrategy.ROUND_ROBIN,
        rotation_interval: int = 10,
        health_check_url: str = "https://httpbin.org/ip",
        health_check_interval: int = 60,
        ban_threshold: int = 3,
        ban_duration: int = 300,
        preferred_countries: Optional[List[str]] = None
    ):
        self.rotation_strategy = rotation_strategy
        self.rotation_interval = rotation_interval
        self.health_check_url = health_check_url
        self.health_check_interval = health_check_interval
        self.ban_threshold = ban_threshold
        self.ban_duration = ban_duration
        self.preferred_countries = preferred_countries or []
        
        self.proxies: List[ProxyInfo] = []
        self.providers: Dict[ProxyProvider, BaseProxyProvider] = {}
        self.sessions: Dict[str, ProxySession] = {}  # domain -> session
        
        self._current_index = 0
        self._request_count = 0
        self._lock = asyncio.Lock()
        self._health_check_task: Optional[asyncio.Task] = None
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def __aenter__(self):
        self._session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._health_check_task:
            self._health_check_task.cancel()
        if self._session:
            await self._session.close()
    
    def add_provider(
        self,
        provider_type: ProxyProvider,
        provider: BaseProxyProvider
    ):
        """Add a proxy provider"""
        self.providers[provider_type] = provider
    
    def add_custom_proxies(self, proxy_urls: List[str]):
        """Add custom proxy URLs"""
        for url in proxy_urls:
            self.proxies.append(ProxyInfo(
                url=url,
                provider=ProxyProvider.CUSTOM,
                proxy_type=ProxyType.DATACENTER
            ))
    
    async def initialize(self):
        """Initialize proxies from all providers"""
        for provider_type, provider in self.providers.items():
            try:
                proxies = await provider.get_proxies()
                self.proxies.extend(proxies)
                logger.info(f"Loaded {len(proxies)} proxies from {provider_type.value}")
            except Exception as e:
                logger.error(f"Failed to load proxies from {provider_type.value}: {e}")
        
        logger.info(f"Total proxies available: {len(self.proxies)}")
        
        # Start health check task
        if self.proxies:
            self._health_check_task = asyncio.create_task(self._health_check_loop())
    
    async def get_proxy(
        self,
        domain: Optional[str] = None,
        country: Optional[str] = None,
        sticky: bool = False
    ) -> Optional[ProxyInfo]:
        """
        Get a proxy based on rotation strategy
        
        Args:
            domain: Target domain (for sticky sessions)
            country: Preferred country
            sticky: Use sticky session for domain
        
        Returns:
            ProxyInfo or None if no proxies available
        """
        if not self.proxies:
            return None
        
        async with self._lock:
            # Check for sticky session
            if sticky and domain:
                session = self.sessions.get(domain)
                if session and not session.is_expired and not session.proxy.is_banned:
                    session.request_count += 1
                    return session.proxy
            
            # Get available proxies (not banned)
            available = [
                p for p in self.proxies
                if not p.is_banned or time.time() > p.ban_until
            ]
            
            # Unban expired proxies
            for proxy in self.proxies:
                if proxy.is_banned and time.time() > proxy.ban_until:
                    proxy.is_banned = False
                    proxy.consecutive_failures = 0
                    logger.info(f"Proxy {proxy.id} unbanned")
            
            if not available:
                logger.warning("No available proxies!")
                return None
            
            # Filter by country if specified
            if country:
                country_proxies = [p for p in available if p.country == country]
                if country_proxies:
                    available = country_proxies
            elif self.preferred_countries:
                country_proxies = [
                    p for p in available
                    if p.country in self.preferred_countries
                ]
                if country_proxies:
                    available = country_proxies
            
            # Select proxy based on strategy
            proxy = self._select_proxy(available)
            
            # Create sticky session if requested
            if sticky and domain and proxy:
                self.sessions[domain] = ProxySession(
                    domain=domain,
                    proxy=proxy
                )
            
            return proxy
    
    def _select_proxy(self, available: List[ProxyInfo]) -> Optional[ProxyInfo]:
        """Select proxy based on rotation strategy"""
        if not available:
            return None
        
        if self.rotation_strategy == RotationStrategy.ROUND_ROBIN:
            self._current_index = (self._current_index + 1) % len(available)
            return available[self._current_index]
        
        elif self.rotation_strategy == RotationStrategy.RANDOM:
            return random.choice(available)
        
        elif self.rotation_strategy == RotationStrategy.LEAST_USED:
            return min(available, key=lambda p: p.total_requests)
        
        elif self.rotation_strategy == RotationStrategy.LEAST_FAILED:
            return min(available, key=lambda p: p.failed_requests)
        
        elif self.rotation_strategy == RotationStrategy.GEO_BASED:
            # Prefer proxies from preferred countries
            if self.preferred_countries:
                preferred = [
                    p for p in available
                    if p.country in self.preferred_countries
                ]
                if preferred:
                    return random.choice(preferred)
            return random.choice(available)
        
        else:
            return available[0]
    
    def report_success(self, proxy: ProxyInfo, response_time: float):
        """Report successful request"""
        proxy.total_requests += 1
        proxy.successful_requests += 1
        proxy.total_response_time += response_time
        proxy.last_used = time.time()
        proxy.last_success = time.time()
        proxy.consecutive_failures = 0
    
    def report_failure(self, proxy: ProxyInfo, reason: Optional[str] = None):
        """Report failed request"""
        proxy.total_requests += 1
        proxy.failed_requests += 1
        proxy.last_used = time.time()
        proxy.last_failure = time.time()
        proxy.consecutive_failures += 1
        
        # Check if should ban
        if proxy.consecutive_failures >= self.ban_threshold:
            proxy.is_banned = True
            proxy.ban_until = time.time() + self.ban_duration
            logger.warning(
                f"Proxy {proxy.id} banned for {self.ban_duration}s "
                f"(reason: {reason}, failures: {proxy.consecutive_failures})"
            )
    
    async def _health_check_loop(self):
        """Periodic health check for all proxies"""
        while True:
            try:
                await asyncio.sleep(self.health_check_interval)
                await self._check_all_proxies()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Health check error: {e}")
    
    async def _check_all_proxies(self):
        """Check health of all proxies"""
        if not self._session:
            self._session = aiohttp.ClientSession()
        
        tasks = [self._check_proxy(proxy) for proxy in self.proxies]
        await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _check_proxy(self, proxy: ProxyInfo):
        """Check health of a single proxy"""
        try:
            start = time.time()
            async with self._session.get(
                self.health_check_url,
                proxy=proxy.url,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as response:
                if response.status == 200:
                    self.report_success(proxy, time.time() - start)
                else:
                    self.report_failure(proxy, f"Status {response.status}")
        except Exception as e:
            self.report_failure(proxy, str(e))
    
    def get_stats(self) -> Dict[str, Any]:
        """Get proxy pool statistics"""
        total = len(self.proxies)
        available = sum(1 for p in self.proxies if not p.is_banned)
        banned = total - available
        
        by_provider = defaultdict(int)
        by_country = defaultdict(int)
        
        for proxy in self.proxies:
            by_provider[proxy.provider.value] += 1
            if proxy.country:
                by_country[proxy.country] += 1
        
        total_requests = sum(p.total_requests for p in self.proxies)
        total_success = sum(p.successful_requests for p in self.proxies)
        
        return {
            "total_proxies": total,
            "available_proxies": available,
            "banned_proxies": banned,
            "by_provider": dict(by_provider),
            "by_country": dict(by_country),
            "total_requests": total_requests,
            "success_rate": total_success / total_requests if total_requests > 0 else 0,
            "active_sessions": len(self.sessions),
        }
    
    def get_proxy_for_provider(
        self,
        provider: ProxyProvider,
        country: Optional[str] = None,
        **kwargs
    ) -> Optional[str]:
        """Get a proxy URL from a specific provider with options"""
        if provider not in self.providers:
            return None
        
        return self.providers[provider].build_proxy_url(
            country=country,
            **kwargs
        )
    
    def clear_sessions(self):
        """Clear all sticky sessions"""
        self.sessions.clear()
    
    def unban_all(self):
        """Unban all proxies"""
        for proxy in self.proxies:
            proxy.is_banned = False
            proxy.ban_until = 0
            proxy.consecutive_failures = 0