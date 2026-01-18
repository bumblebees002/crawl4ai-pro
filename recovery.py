"""
Robust Error Recovery & Adaptive Learning
Features: Self-healing, learned rules, block detection, automatic retries
"""

import asyncio
import json
import logging
import os
import random
import re
import time
from enum import Enum
from typing import Optional, Dict, List, Any, Callable, Tuple
from dataclasses import dataclass, field
from collections import defaultdict
from pathlib import Path

logger = logging.getLogger(__name__)


class FailureType(Enum):
    """Types of failures"""
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    HTTP_ERROR = "http_error"
    BLOCKED = "blocked"
    CAPTCHA = "captcha"
    RATE_LIMITED = "rate_limited"
    PARSE_ERROR = "parse_error"
    UNKNOWN = "unknown"


class RecoveryAction(Enum):
    """Recovery actions"""
    RETRY = "retry"
    RETRY_WITH_DELAY = "retry_with_delay"
    ROTATE_PROXY = "rotate_proxy"
    SOLVE_CAPTCHA = "solve_captcha"
    CHANGE_HEADERS = "change_headers"
    REDUCE_RATE = "reduce_rate"
    SKIP = "skip"
    ABORT = "abort"


@dataclass
class FailureRecord:
    """Record of a failure"""
    url: str
    domain: str
    failure_type: FailureType
    error_message: str
    timestamp: float = field(default_factory=time.time)
    http_status: Optional[int] = None
    response_snippet: Optional[str] = None
    recovery_action: Optional[RecoveryAction] = None
    recovery_success: bool = False


@dataclass
class DomainRule:
    """Learned rules for a domain"""
    domain: str
    
    # Rate limiting
    min_delay: float = 1.0
    max_concurrent: int = 2
    
    # Headers
    required_headers: Dict[str, str] = field(default_factory=dict)
    user_agent_type: str = "desktop"  # desktop, mobile, bot
    
    # Proxy
    requires_proxy: bool = False
    proxy_type: str = "residential"  # residential, datacenter
    
    # CAPTCHA
    has_captcha: bool = False
    captcha_type: Optional[str] = None
    
    # Block patterns
    block_indicators: List[str] = field(default_factory=list)
    
    # Success patterns
    success_indicators: List[str] = field(default_factory=list)
    
    # Statistics
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    last_success: float = 0.0
    last_failure: float = 0.0
    
    # Learning
    learned_at: float = field(default_factory=time.time)
    confidence: float = 0.5
    
    @property
    def success_rate(self) -> float:
        if self.total_requests == 0:
            return 0.5
        return self.successful_requests / self.total_requests


class BlockDetector:
    """Detect various types of blocks and challenges"""
    
    # Common block indicators
    BLOCK_PATTERNS = {
        "cloudflare": [
            r"checking your browser",
            r"just a moment",
            r"ray id",
            r"cloudflare",
            r"cf-browser-verification",
            r"__cf_chl_",
        ],
        "captcha": [
            r"captcha",
            r"recaptcha",
            r"hcaptcha",
            r"verify you are human",
            r"prove you're not a robot",
            r"security check",
        ],
        "rate_limit": [
            r"rate limit",
            r"too many requests",
            r"slow down",
            r"try again later",
            r"429",
        ],
        "access_denied": [
            r"access denied",
            r"forbidden",
            r"blocked",
            r"not authorized",
            r"permission denied",
        ],
        "bot_detection": [
            r"bot detected",
            r"automated access",
            r"suspicious activity",
            r"unusual traffic",
            r"pardon our interruption",
        ],
        "geo_block": [
            r"not available in your (country|region)",
            r"geo.?block",
            r"this content is not available",
            r"restricted in your location",
        ]
    }
    
    # HTTP status codes indicating blocks
    BLOCK_STATUS_CODES = {
        403: FailureType.BLOCKED,
        429: FailureType.RATE_LIMITED,
        503: FailureType.BLOCKED,
        520: FailureType.BLOCKED,  # Cloudflare
        521: FailureType.BLOCKED,
        522: FailureType.TIMEOUT,
        523: FailureType.BLOCKED,
        524: FailureType.TIMEOUT,
    }
    
    @classmethod
    def detect(
        cls,
        html: str,
        status_code: Optional[int] = None,
        headers: Optional[Dict] = None
    ) -> Tuple[bool, FailureType, str]:
        """
        Detect if response indicates a block
        
        Returns:
            (is_blocked, failure_type, reason)
        """
        # Check status code first
        if status_code and status_code in cls.BLOCK_STATUS_CODES:
            return True, cls.BLOCK_STATUS_CODES[status_code], f"HTTP {status_code}"
        
        # Check HTML content
        html_lower = html.lower()
        
        for block_type, patterns in cls.BLOCK_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, html_lower):
                    if block_type == "captcha":
                        return True, FailureType.CAPTCHA, f"CAPTCHA detected: {pattern}"
                    elif block_type == "rate_limit":
                        return True, FailureType.RATE_LIMITED, f"Rate limited: {pattern}"
                    else:
                        return True, FailureType.BLOCKED, f"Blocked ({block_type}): {pattern}"
        
        # Check for very short responses (might be block page)
        if len(html) < 500 and status_code and status_code != 200:
            return True, FailureType.BLOCKED, "Suspiciously short response"
        
        return False, FailureType.UNKNOWN, ""
    
    @classmethod
    def get_block_type(cls, html: str) -> Optional[str]:
        """Get specific block type (cloudflare, captcha, etc.)"""
        html_lower = html.lower()
        
        for block_type, patterns in cls.BLOCK_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, html_lower):
                    return block_type
        
        return None


class AdaptiveLearner:
    """
    Learn and adapt crawling strategies based on failures and successes
    """
    
    def __init__(self, rules_file: str = "./crawl_rules.json"):
        self.rules_file = rules_file
        self.domain_rules: Dict[str, DomainRule] = {}
        self.failure_history: List[FailureRecord] = []
        self._load_rules()
    
    def _load_rules(self):
        """Load learned rules from file"""
        if os.path.exists(self.rules_file):
            try:
                with open(self.rules_file, "r") as f:
                    data = json.load(f)
                    for domain, rule_data in data.get("rules", {}).items():
                        self.domain_rules[domain] = DomainRule(
                            domain=domain,
                            **{k: v for k, v in rule_data.items() if k != "domain"}
                        )
                logger.info(f"Loaded {len(self.domain_rules)} domain rules")
            except Exception as e:
                logger.error(f"Failed to load rules: {e}")
    
    def _save_rules(self):
        """Save learned rules to file"""
        try:
            data = {
                "rules": {
                    domain: {
                        "min_delay": rule.min_delay,
                        "max_concurrent": rule.max_concurrent,
                        "required_headers": rule.required_headers,
                        "user_agent_type": rule.user_agent_type,
                        "requires_proxy": rule.requires_proxy,
                        "proxy_type": rule.proxy_type,
                        "has_captcha": rule.has_captcha,
                        "captcha_type": rule.captcha_type,
                        "block_indicators": rule.block_indicators,
                        "success_indicators": rule.success_indicators,
                        "total_requests": rule.total_requests,
                        "successful_requests": rule.successful_requests,
                        "failed_requests": rule.failed_requests,
                        "confidence": rule.confidence,
                    }
                    for domain, rule in self.domain_rules.items()
                },
                "updated_at": time.time()
            }
            
            with open(self.rules_file, "w") as f:
                json.dump(data, f, indent=2)
                
        except Exception as e:
            logger.error(f"Failed to save rules: {e}")
    
    def get_domain(self, url: str) -> str:
        """Extract domain from URL"""
        from urllib.parse import urlparse
        parsed = urlparse(url)
        return parsed.netloc
    
    def get_rule(self, url: str) -> DomainRule:
        """Get or create rule for domain"""
        domain = self.get_domain(url)
        
        if domain not in self.domain_rules:
            self.domain_rules[domain] = DomainRule(domain=domain)
        
        return self.domain_rules[domain]
    
    def record_success(
        self,
        url: str,
        response_time: float,
        html: Optional[str] = None
    ):
        """Record a successful request"""
        rule = self.get_rule(url)
        rule.total_requests += 1
        rule.successful_requests += 1
        rule.last_success = time.time()
        
        # Increase confidence
        rule.confidence = min(1.0, rule.confidence + 0.05)
        
        # Learn success indicators
        if html and len(rule.success_indicators) < 5:
            # Extract potential success indicators
            # (e.g., specific elements that appear on successful pages)
            pass
        
        self._save_rules()
    
    def record_failure(
        self,
        url: str,
        failure_type: FailureType,
        error_message: str,
        http_status: Optional[int] = None,
        html: Optional[str] = None
    ) -> FailureRecord:
        """Record a failure and learn from it"""
        domain = self.get_domain(url)
        rule = self.get_rule(url)
        
        rule.total_requests += 1
        rule.failed_requests += 1
        rule.last_failure = time.time()
        
        # Decrease confidence
        rule.confidence = max(0.1, rule.confidence - 0.1)
        
        # Create failure record
        record = FailureRecord(
            url=url,
            domain=domain,
            failure_type=failure_type,
            error_message=error_message,
            http_status=http_status,
            response_snippet=html[:500] if html else None
        )
        
        self.failure_history.append(record)
        
        # Learn from failure
        self._learn_from_failure(rule, record, html)
        
        self._save_rules()
        
        return record
    
    def _learn_from_failure(
        self,
        rule: DomainRule,
        record: FailureRecord,
        html: Optional[str]
    ):
        """Learn from a failure to improve future requests"""
        
        if record.failure_type == FailureType.RATE_LIMITED:
            # Increase delay
            rule.min_delay = min(rule.min_delay * 1.5, 30.0)
            rule.max_concurrent = max(1, rule.max_concurrent - 1)
            logger.info(f"Learned: {rule.domain} needs slower rate (delay: {rule.min_delay}s)")
        
        elif record.failure_type == FailureType.BLOCKED:
            # Mark as requiring proxy
            rule.requires_proxy = True
            
            # Learn block indicators
            if html:
                block_type = BlockDetector.get_block_type(html)
                if block_type and block_type not in rule.block_indicators:
                    rule.block_indicators.append(block_type)
            
            logger.info(f"Learned: {rule.domain} requires proxy")
        
        elif record.failure_type == FailureType.CAPTCHA:
            rule.has_captcha = True
            
            # Try to identify CAPTCHA type
            if html:
                if "recaptcha" in html.lower():
                    rule.captcha_type = "recaptcha"
                elif "hcaptcha" in html.lower():
                    rule.captcha_type = "hcaptcha"
                elif "turnstile" in html.lower():
                    rule.captcha_type = "turnstile"
            
            logger.info(f"Learned: {rule.domain} has CAPTCHA ({rule.captcha_type})")
    
    def suggest_recovery(
        self,
        record: FailureRecord,
        retry_count: int = 0
    ) -> RecoveryAction:
        """Suggest recovery action based on failure and learned rules"""
        rule = self.get_rule(record.url)
        
        # Max retries reached
        if retry_count >= 3:
            return RecoveryAction.SKIP
        
        if record.failure_type == FailureType.TIMEOUT:
            return RecoveryAction.RETRY_WITH_DELAY
        
        elif record.failure_type == FailureType.CONNECTION_ERROR:
            if retry_count < 2:
                return RecoveryAction.RETRY
            return RecoveryAction.ROTATE_PROXY
        
        elif record.failure_type == FailureType.RATE_LIMITED:
            return RecoveryAction.REDUCE_RATE
        
        elif record.failure_type == FailureType.BLOCKED:
            if not rule.requires_proxy:
                return RecoveryAction.ROTATE_PROXY
            return RecoveryAction.CHANGE_HEADERS
        
        elif record.failure_type == FailureType.CAPTCHA:
            return RecoveryAction.SOLVE_CAPTCHA
        
        elif record.failure_type == FailureType.HTTP_ERROR:
            if record.http_status and record.http_status >= 500:
                return RecoveryAction.RETRY_WITH_DELAY
            return RecoveryAction.SKIP
        
        return RecoveryAction.RETRY


class ErrorRecovery:
    """
    Robust error recovery with automatic retries and adaptation
    """
    
    # User agent pools
    USER_AGENTS = {
        "desktop": [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
        ],
        "mobile": [
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1",
            "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        ],
        "bot": [
            "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
            "Mozilla/5.0 (compatible; Bingbot/2.0; +http://www.bing.com/bingbot.htm)",
        ]
    }
    
    def __init__(
        self,
        learner: Optional[AdaptiveLearner] = None,
        max_retries: int = 3,
        base_delay: float = 1.0,
        backoff_factor: float = 2.0,
        proxy_manager=None,
        captcha_solver=None
    ):
        self.learner = learner or AdaptiveLearner()
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.backoff_factor = backoff_factor
        self.proxy_manager = proxy_manager
        self.captcha_solver = captcha_solver
        
        self._current_delays: Dict[str, float] = defaultdict(lambda: base_delay)
    
    def get_headers(self, url: str) -> Dict[str, str]:
        """Get appropriate headers for URL based on learned rules"""
        rule = self.learner.get_rule(url)
        
        # Select user agent
        ua_type = rule.user_agent_type
        user_agent = random.choice(self.USER_AGENTS.get(ua_type, self.USER_AGENTS["desktop"]))
        
        headers = {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        }
        
        # Add any required headers from learned rules
        headers.update(rule.required_headers)
        
        return headers
    
    def get_delay(self, url: str) -> float:
        """Get appropriate delay for URL"""
        rule = self.learner.get_rule(url)
        domain = self.learner.get_domain(url)
        
        # Use learned minimum delay
        min_delay = rule.min_delay
        
        # Add some randomization
        delay = min_delay + random.uniform(0, min_delay * 0.5)
        
        # Check if we need extra delay due to recent failures
        current = self._current_delays[domain]
        if current > min_delay:
            delay = current
        
        return delay
    
    async def execute_with_recovery(
        self,
        crawl_func: Callable,
        url: str,
        **kwargs
    ) -> Tuple[bool, Any, Optional[str]]:
        """
        Execute a crawl function with automatic error recovery
        
        Args:
            crawl_func: Async function to execute
            url: URL being crawled
            **kwargs: Additional arguments for crawl_func
        
        Returns:
            (success, result, error_message)
        """
        rule = self.learner.get_rule(url)
        domain = self.learner.get_domain(url)
        
        retry_count = 0
        last_error = None
        
        while retry_count <= self.max_retries:
            try:
                # Apply delay
                delay = self.get_delay(url)
                if retry_count > 0:
                    delay *= (self.backoff_factor ** retry_count)
                
                await asyncio.sleep(delay)
                
                # Get headers
                headers = self.get_headers(url)
                
                # Get proxy if needed
                proxy = None
                if rule.requires_proxy and self.proxy_manager:
                    proxy_info = await self.proxy_manager.get_proxy(domain=domain)
                    if proxy_info:
                        proxy = proxy_info.url
                
                # Execute crawl
                start_time = time.time()
                result = await crawl_func(url, headers=headers, proxy=proxy, **kwargs)
                response_time = time.time() - start_time
                
                # Check for blocks in response
                if isinstance(result, dict):
                    html = result.get("html", "") or result.get("cleaned_html", "")
                    status = result.get("status_code")
                    
                    is_blocked, failure_type, reason = BlockDetector.detect(html, status)
                    
                    if is_blocked:
                        raise BlockedError(failure_type, reason, html)
                
                # Success!
                self.learner.record_success(url, response_time)
                self._current_delays[domain] = self.base_delay
                
                return True, result, None
                
            except BlockedError as e:
                record = self.learner.record_failure(
                    url=url,
                    failure_type=e.failure_type,
                    error_message=e.reason,
                    html=e.html
                )
                
                action = self.learner.suggest_recovery(record, retry_count)
                last_error = e.reason
                
                if action == RecoveryAction.SOLVE_CAPTCHA and self.captcha_solver:
                    # Try to solve CAPTCHA
                    solution = await self.captcha_solver.solve_from_html(e.html, url)
                    if solution and solution.success:
                        # Retry with CAPTCHA token
                        kwargs["captcha_token"] = solution.token
                        retry_count += 1
                        continue
                
                elif action == RecoveryAction.ROTATE_PROXY and self.proxy_manager:
                    # Report failure and get new proxy
                    if proxy:
                        proxy_info = await self.proxy_manager.get_proxy(domain=domain)
                        if proxy_info:
                            self.proxy_manager.report_failure(proxy_info, e.reason)
                    retry_count += 1
                    continue
                
                elif action == RecoveryAction.REDUCE_RATE:
                    self._current_delays[domain] *= 2
                    retry_count += 1
                    continue
                
                elif action == RecoveryAction.SKIP:
                    break
                
                retry_count += 1
                
            except asyncio.TimeoutError:
                record = self.learner.record_failure(
                    url=url,
                    failure_type=FailureType.TIMEOUT,
                    error_message="Request timeout"
                )
                last_error = "Timeout"
                retry_count += 1
                
            except Exception as e:
                record = self.learner.record_failure(
                    url=url,
                    failure_type=FailureType.UNKNOWN,
                    error_message=str(e)
                )
                last_error = str(e)
                retry_count += 1
        
        return False, None, last_error


class BlockedError(Exception):
    """Exception raised when a request is blocked"""
    
    def __init__(self, failure_type: FailureType, reason: str, html: str = ""):
        self.failure_type = failure_type
        self.reason = reason
        self.html = html
        super().__init__(reason)