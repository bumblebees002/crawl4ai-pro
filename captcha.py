"""
Auto-CAPTCHA Solver Integration
Supports: CapSolver, 2Captcha, Anti-Captcha
Auto-detects: Cloudflare Turnstile, reCAPTCHA v2/v3, hCaptcha, PerimeterX
"""

import asyncio
import aiohttp
import re
import json
import logging
from enum import Enum
from typing import Optional, Dict, Any, Tuple
from dataclasses import dataclass
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class CaptchaType(Enum):
    """Supported CAPTCHA types"""
    RECAPTCHA_V2 = "recaptcha_v2"
    RECAPTCHA_V3 = "recaptcha_v3"
    RECAPTCHA_ENTERPRISE = "recaptcha_enterprise"
    HCAPTCHA = "hcaptcha"
    CLOUDFLARE_TURNSTILE = "cloudflare_turnstile"
    FUNCAPTCHA = "funcaptcha"
    PERIMETERX = "perimeterx"
    DATADOME = "datadome"
    IMAGE_CAPTCHA = "image_captcha"
    TEXT_CAPTCHA = "text_captcha"
    UNKNOWN = "unknown"


@dataclass
class CaptchaChallenge:
    """Represents a detected CAPTCHA challenge"""
    captcha_type: CaptchaType
    site_key: Optional[str] = None
    page_url: Optional[str] = None
    action: Optional[str] = None  # For reCAPTCHA v3
    min_score: Optional[float] = None  # For reCAPTCHA v3
    data_s: Optional[str] = None  # For hCaptcha
    enterprise_payload: Optional[Dict] = None
    image_base64: Optional[str] = None  # For image CAPTCHA
    extra_data: Optional[Dict] = None


@dataclass
class CaptchaSolution:
    """CAPTCHA solution result"""
    success: bool
    token: Optional[str] = None
    solution: Optional[str] = None  # For image/text CAPTCHA
    error: Optional[str] = None
    cost: float = 0.0
    solve_time: float = 0.0
    solver_used: Optional[str] = None


class BaseCaptchaSolver(ABC):
    """Base class for CAPTCHA solvers"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session: Optional[aiohttp.ClientSession] = None
    
    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    @abstractmethod
    async def solve(self, challenge: CaptchaChallenge) -> CaptchaSolution:
        """Solve a CAPTCHA challenge"""
        pass
    
    @abstractmethod
    async def get_balance(self) -> float:
        """Get account balance"""
        pass


class CapSolverClient(BaseCaptchaSolver):
    """CapSolver.com integration"""
    
    BASE_URL = "https://api.capsolver.com"
    
    TASK_TYPES = {
        CaptchaType.RECAPTCHA_V2: "ReCaptchaV2TaskProxyLess",
        CaptchaType.RECAPTCHA_V3: "ReCaptchaV3TaskProxyLess",
        CaptchaType.RECAPTCHA_ENTERPRISE: "ReCaptchaV2EnterpriseTaskProxyLess",
        CaptchaType.HCAPTCHA: "HCaptchaTaskProxyLess",
        CaptchaType.CLOUDFLARE_TURNSTILE: "AntiTurnstileTaskProxyLess",
        CaptchaType.FUNCAPTCHA: "FunCaptchaTaskProxyLess",
        CaptchaType.IMAGE_CAPTCHA: "ImageToTextTask",
    }
    
    async def solve(self, challenge: CaptchaChallenge) -> CaptchaSolution:
        """Solve CAPTCHA using CapSolver"""
        import time
        start_time = time.time()
        
        if not self.session:
            self.session = aiohttp.ClientSession()
        
        try:
            # Create task
            task_type = self.TASK_TYPES.get(challenge.captcha_type)
            if not task_type:
                return CaptchaSolution(
                    success=False,
                    error=f"Unsupported CAPTCHA type: {challenge.captcha_type}"
                )
            
            task_data = {"type": task_type}
            
            if challenge.captcha_type == CaptchaType.IMAGE_CAPTCHA:
                task_data["body"] = challenge.image_base64
            else:
                task_data["websiteURL"] = challenge.page_url
                task_data["websiteKey"] = challenge.site_key
                
                if challenge.captcha_type == CaptchaType.RECAPTCHA_V3:
                    task_data["pageAction"] = challenge.action or "verify"
                    task_data["minScore"] = challenge.min_score or 0.7
                
                if challenge.data_s:
                    task_data["data"] = challenge.data_s
                
                if challenge.enterprise_payload:
                    task_data["enterprisePayload"] = challenge.enterprise_payload
            
            # Create task request
            create_response = await self.session.post(
                f"{self.BASE_URL}/createTask",
                json={
                    "clientKey": self.api_key,
                    "task": task_data
                }
            )
            create_data = await create_response.json()
            
            if create_data.get("errorId", 0) != 0:
                return CaptchaSolution(
                    success=False,
                    error=create_data.get("errorDescription", "Unknown error"),
                    solver_used="capsolver"
                )
            
            task_id = create_data.get("taskId")
            
            # Poll for result
            max_attempts = 60
            for _ in range(max_attempts):
                await asyncio.sleep(2)
                
                result_response = await self.session.post(
                    f"{self.BASE_URL}/getTaskResult",
                    json={
                        "clientKey": self.api_key,
                        "taskId": task_id
                    }
                )
                result_data = await result_response.json()
                
                if result_data.get("errorId", 0) != 0:
                    return CaptchaSolution(
                        success=False,
                        error=result_data.get("errorDescription", "Unknown error"),
                        solver_used="capsolver"
                    )
                
                status = result_data.get("status")
                if status == "ready":
                    solution = result_data.get("solution", {})
                    return CaptchaSolution(
                        success=True,
                        token=solution.get("gRecaptchaResponse") or solution.get("token"),
                        solution=solution.get("text"),
                        cost=result_data.get("cost", 0),
                        solve_time=time.time() - start_time,
                        solver_used="capsolver"
                    )
            
            return CaptchaSolution(
                success=False,
                error="Timeout waiting for solution",
                solve_time=time.time() - start_time,
                solver_used="capsolver"
            )
            
        except Exception as e:
            logger.error(f"CapSolver error: {e}")
            return CaptchaSolution(
                success=False,
                error=str(e),
                solve_time=time.time() - start_time,
                solver_used="capsolver"
            )
    
    async def get_balance(self) -> float:
        """Get CapSolver account balance"""
        if not self.session:
            self.session = aiohttp.ClientSession()
        
        response = await self.session.post(
            f"{self.BASE_URL}/getBalance",
            json={"clientKey": self.api_key}
        )
        data = await response.json()
        return data.get("balance", 0.0)


class TwoCaptchaClient(BaseCaptchaSolver):
    """2Captcha.com integration"""
    
    BASE_URL = "https://2captcha.com"
    
    async def solve(self, challenge: CaptchaChallenge) -> CaptchaSolution:
        """Solve CAPTCHA using 2Captcha"""
        import time
        start_time = time.time()
        
        if not self.session:
            self.session = aiohttp.ClientSession()
        
        try:
            # Build request parameters
            params = {
                "key": self.api_key,
                "json": 1
            }
            
            if challenge.captcha_type == CaptchaType.RECAPTCHA_V2:
                params["method"] = "userrecaptcha"
                params["googlekey"] = challenge.site_key
                params["pageurl"] = challenge.page_url
                
            elif challenge.captcha_type == CaptchaType.RECAPTCHA_V3:
                params["method"] = "userrecaptcha"
                params["version"] = "v3"
                params["googlekey"] = challenge.site_key
                params["pageurl"] = challenge.page_url
                params["action"] = challenge.action or "verify"
                params["min_score"] = challenge.min_score or 0.7
                
            elif challenge.captcha_type == CaptchaType.HCAPTCHA:
                params["method"] = "hcaptcha"
                params["sitekey"] = challenge.site_key
                params["pageurl"] = challenge.page_url
                
            elif challenge.captcha_type == CaptchaType.CLOUDFLARE_TURNSTILE:
                params["method"] = "turnstile"
                params["sitekey"] = challenge.site_key
                params["pageurl"] = challenge.page_url
                
            elif challenge.captcha_type == CaptchaType.IMAGE_CAPTCHA:
                params["method"] = "base64"
                params["body"] = challenge.image_base64
                
            else:
                return CaptchaSolution(
                    success=False,
                    error=f"Unsupported CAPTCHA type: {challenge.captcha_type}"
                )
            
            # Submit task
            submit_response = await self.session.get(
                f"{self.BASE_URL}/in.php",
                params=params
            )
            submit_data = await submit_response.json()
            
            if submit_data.get("status") != 1:
                return CaptchaSolution(
                    success=False,
                    error=submit_data.get("request", "Unknown error"),
                    solver_used="2captcha"
                )
            
            task_id = submit_data.get("request")
            
            # Poll for result
            max_attempts = 60
            for _ in range(max_attempts):
                await asyncio.sleep(5)
                
                result_response = await self.session.get(
                    f"{self.BASE_URL}/res.php",
                    params={
                        "key": self.api_key,
                        "action": "get",
                        "id": task_id,
                        "json": 1
                    }
                )
                result_data = await result_response.json()
                
                if result_data.get("status") == 1:
                    return CaptchaSolution(
                        success=True,
                        token=result_data.get("request"),
                        solve_time=time.time() - start_time,
                        solver_used="2captcha"
                    )
                elif result_data.get("request") != "CAPCHA_NOT_READY":
                    return CaptchaSolution(
                        success=False,
                        error=result_data.get("request", "Unknown error"),
                        solve_time=time.time() - start_time,
                        solver_used="2captcha"
                    )
            
            return CaptchaSolution(
                success=False,
                error="Timeout waiting for solution",
                solve_time=time.time() - start_time,
                solver_used="2captcha"
            )
            
        except Exception as e:
            logger.error(f"2Captcha error: {e}")
            return CaptchaSolution(
                success=False,
                error=str(e),
                solve_time=time.time() - start_time,
                solver_used="2captcha"
            )
    
    async def get_balance(self) -> float:
        """Get 2Captcha account balance"""
        if not self.session:
            self.session = aiohttp.ClientSession()
        
        response = await self.session.get(
            f"{self.BASE_URL}/res.php",
            params={
                "key": self.api_key,
                "action": "getbalance",
                "json": 1
            }
        )
        data = await response.json()
        return float(data.get("request", 0))


class AntiCaptchaClient(BaseCaptchaSolver):
    """Anti-Captcha.com integration"""
    
    BASE_URL = "https://api.anti-captcha.com"
    
    TASK_TYPES = {
        CaptchaType.RECAPTCHA_V2: "RecaptchaV2TaskProxyless",
        CaptchaType.RECAPTCHA_V3: "RecaptchaV3TaskProxyless",
        CaptchaType.RECAPTCHA_ENTERPRISE: "RecaptchaV2EnterpriseTaskProxyless",
        CaptchaType.HCAPTCHA: "HCaptchaTaskProxyless",
        CaptchaType.CLOUDFLARE_TURNSTILE: "TurnstileTaskProxyless",
        CaptchaType.FUNCAPTCHA: "FunCaptchaTaskProxyless",
        CaptchaType.IMAGE_CAPTCHA: "ImageToTextTask",
    }
    
    async def solve(self, challenge: CaptchaChallenge) -> CaptchaSolution:
        """Solve CAPTCHA using Anti-Captcha"""
        import time
        start_time = time.time()
        
        if not self.session:
            self.session = aiohttp.ClientSession()
        
        try:
            task_type = self.TASK_TYPES.get(challenge.captcha_type)
            if not task_type:
                return CaptchaSolution(
                    success=False,
                    error=f"Unsupported CAPTCHA type: {challenge.captcha_type}"
                )
            
            task_data = {"type": task_type}
            
            if challenge.captcha_type == CaptchaType.IMAGE_CAPTCHA:
                task_data["body"] = challenge.image_base64
            else:
                task_data["websiteURL"] = challenge.page_url
                task_data["websiteKey"] = challenge.site_key
                
                if challenge.captcha_type == CaptchaType.RECAPTCHA_V3:
                    task_data["pageAction"] = challenge.action or "verify"
                    task_data["minScore"] = challenge.min_score or 0.7
            
            # Create task
            create_response = await self.session.post(
                f"{self.BASE_URL}/createTask",
                json={
                    "clientKey": self.api_key,
                    "task": task_data
                }
            )
            create_data = await create_response.json()
            
            if create_data.get("errorId", 0) != 0:
                return CaptchaSolution(
                    success=False,
                    error=create_data.get("errorDescription", "Unknown error"),
                    solver_used="anticaptcha"
                )
            
            task_id = create_data.get("taskId")
            
            # Poll for result
            max_attempts = 60
            for _ in range(max_attempts):
                await asyncio.sleep(3)
                
                result_response = await self.session.post(
                    f"{self.BASE_URL}/getTaskResult",
                    json={
                        "clientKey": self.api_key,
                        "taskId": task_id
                    }
                )
                result_data = await result_response.json()
                
                if result_data.get("errorId", 0) != 0:
                    return CaptchaSolution(
                        success=False,
                        error=result_data.get("errorDescription", "Unknown error"),
                        solver_used="anticaptcha"
                    )
                
                status = result_data.get("status")
                if status == "ready":
                    solution = result_data.get("solution", {})
                    return CaptchaSolution(
                        success=True,
                        token=solution.get("gRecaptchaResponse") or solution.get("token"),
                        solution=solution.get("text"),
                        cost=result_data.get("cost", 0),
                        solve_time=time.time() - start_time,
                        solver_used="anticaptcha"
                    )
            
            return CaptchaSolution(
                success=False,
                error="Timeout waiting for solution",
                solve_time=time.time() - start_time,
                solver_used="anticaptcha"
            )
            
        except Exception as e:
            logger.error(f"Anti-Captcha error: {e}")
            return CaptchaSolution(
                success=False,
                error=str(e),
                solve_time=time.time() - start_time,
                solver_used="anticaptcha"
            )
    
    async def get_balance(self) -> float:
        """Get Anti-Captcha account balance"""
        if not self.session:
            self.session = aiohttp.ClientSession()
        
        response = await self.session.post(
            f"{self.BASE_URL}/getBalance",
            json={"clientKey": self.api_key}
        )
        data = await response.json()
        return data.get("balance", 0.0)


class CaptchaDetector:
    """Auto-detect CAPTCHA type from HTML content"""
    
    # Detection patterns
    PATTERNS = {
        CaptchaType.RECAPTCHA_V2: [
            r'class=["\']g-recaptcha["\']',
            r'data-sitekey=["\']([^"\']+)["\']',
            r'grecaptcha\.render',
            r'www\.google\.com/recaptcha/api2',
        ],
        CaptchaType.RECAPTCHA_V3: [
            r'grecaptcha\.execute',
            r'recaptcha/api\.js\?render=',
            r'grecaptcha\.ready',
        ],
        CaptchaType.HCAPTCHA: [
            r'class=["\']h-captcha["\']',
            r'data-sitekey=["\']([^"\']+)["\'].*hcaptcha',
            r'hcaptcha\.com/1/api\.js',
            r'hcaptcha\.render',
        ],
        CaptchaType.CLOUDFLARE_TURNSTILE: [
            r'cf-turnstile',
            r'challenges\.cloudflare\.com/turnstile',
            r'turnstile\.render',
            r'data-sitekey=["\']([^"\']+)["\'].*turnstile',
        ],
        CaptchaType.FUNCAPTCHA: [
            r'funcaptcha',
            r'arkoselabs\.com',
            r'data-pkey=["\']([^"\']+)["\']',
        ],
        CaptchaType.PERIMETERX: [
            r'_px[23]?',
            r'perimeterx\.net',
            r'px-captcha',
        ],
        CaptchaType.DATADOME: [
            r'datadome',
            r'dd\.js',
            r'captcha\.datadome\.co',
        ],
    }
    
    SITEKEY_PATTERNS = {
        CaptchaType.RECAPTCHA_V2: r'data-sitekey=["\']([^"\']+)["\']',
        CaptchaType.RECAPTCHA_V3: r'grecaptcha\.execute\(["\']([^"\']+)["\']',
        CaptchaType.HCAPTCHA: r'data-sitekey=["\']([^"\']+)["\']',
        CaptchaType.CLOUDFLARE_TURNSTILE: r'data-sitekey=["\']([^"\']+)["\']',
        CaptchaType.FUNCAPTCHA: r'data-pkey=["\']([^"\']+)["\']',
    }
    
    @classmethod
    def detect(cls, html: str, url: str) -> Optional[CaptchaChallenge]:
        """Detect CAPTCHA type and extract site key from HTML"""
        html_lower = html.lower()
        
        for captcha_type, patterns in cls.PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, html, re.IGNORECASE):
                    # Found a match, try to extract site key
                    site_key = None
                    if captcha_type in cls.SITEKEY_PATTERNS:
                        key_match = re.search(
                            cls.SITEKEY_PATTERNS[captcha_type],
                            html,
                            re.IGNORECASE
                        )
                        if key_match:
                            site_key = key_match.group(1)
                    
                    # Extract action for reCAPTCHA v3
                    action = None
                    if captcha_type == CaptchaType.RECAPTCHA_V3:
                        action_match = re.search(
                            r'action["\']?\s*[:=]\s*["\']([^"\']+)["\']',
                            html,
                            re.IGNORECASE
                        )
                        if action_match:
                            action = action_match.group(1)
                    
                    return CaptchaChallenge(
                        captcha_type=captcha_type,
                        site_key=site_key,
                        page_url=url,
                        action=action
                    )
        
        return None
    
    @classmethod
    def is_blocked(cls, html: str) -> Tuple[bool, Optional[str]]:
        """Check if page shows a block/challenge page"""
        block_indicators = [
            (r'access\s+denied', "Access Denied"),
            (r'blocked', "Blocked"),
            (r'please\s+verify', "Verification Required"),
            (r'checking\s+your\s+browser', "Browser Check"),
            (r'just\s+a\s+moment', "Cloudflare Challenge"),
            (r'ray\s+id', "Cloudflare Block"),
            (r'attention\s+required', "Attention Required"),
            (r'pardon\s+our\s+interruption', "Bot Detection"),
            (r'are\s+you\s+a\s+robot', "Robot Check"),
            (r'unusual\s+traffic', "Unusual Traffic"),
            (r'rate\s+limit', "Rate Limited"),
            (r'too\s+many\s+requests', "Too Many Requests"),
        ]
        
        html_lower = html.lower()
        for pattern, reason in block_indicators:
            if re.search(pattern, html_lower):
                return True, reason
        
        return False, None


class CaptchaSolver:
    """
    Unified CAPTCHA solver with auto-detection and fallback support
    """
    
    def __init__(
        self,
        capsolver_key: Optional[str] = None,
        twocaptcha_key: Optional[str] = None,
        anticaptcha_key: Optional[str] = None,
        preferred_solver: str = "capsolver"
    ):
        self.solvers: Dict[str, BaseCaptchaSolver] = {}
        
        if capsolver_key:
            self.solvers["capsolver"] = CapSolverClient(capsolver_key)
        if twocaptcha_key:
            self.solvers["2captcha"] = TwoCaptchaClient(twocaptcha_key)
        if anticaptcha_key:
            self.solvers["anticaptcha"] = AntiCaptchaClient(anticaptcha_key)
        
        self.preferred_solver = preferred_solver
        self.detector = CaptchaDetector()
        self._sessions_started = False
    
    async def __aenter__(self):
        for solver in self.solvers.values():
            await solver.__aenter__()
        self._sessions_started = True
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        for solver in self.solvers.values():
            await solver.__aexit__(exc_type, exc_val, exc_tb)
        self._sessions_started = False
    
    def detect_captcha(self, html: str, url: str) -> Optional[CaptchaChallenge]:
        """Detect CAPTCHA in HTML content"""
        return self.detector.detect(html, url)
    
    def is_blocked(self, html: str) -> Tuple[bool, Optional[str]]:
        """Check if page is blocked"""
        return self.detector.is_blocked(html)
    
    async def solve(
        self,
        challenge: CaptchaChallenge,
        fallback: bool = True
    ) -> CaptchaSolution:
        """
        Solve a CAPTCHA challenge
        
        Args:
            challenge: The CAPTCHA challenge to solve
            fallback: If True, try other solvers if preferred fails
        
        Returns:
            CaptchaSolution with the result
        """
        if not self.solvers:
            return CaptchaSolution(
                success=False,
                error="No CAPTCHA solvers configured"
            )
        
        # Determine solver order
        solver_order = []
        if self.preferred_solver in self.solvers:
            solver_order.append(self.preferred_solver)
        
        if fallback:
            for name in self.solvers:
                if name not in solver_order:
                    solver_order.append(name)
        
        # Try each solver
        last_error = None
        for solver_name in solver_order:
            solver = self.solvers[solver_name]
            logger.info(f"Attempting to solve {challenge.captcha_type.value} with {solver_name}")
            
            try:
                solution = await solver.solve(challenge)
                if solution.success:
                    logger.info(f"CAPTCHA solved by {solver_name} in {solution.solve_time:.2f}s")
                    return solution
                else:
                    last_error = solution.error
                    logger.warning(f"{solver_name} failed: {solution.error}")
            except Exception as e:
                last_error = str(e)
                logger.error(f"{solver_name} error: {e}")
        
        return CaptchaSolution(
            success=False,
            error=f"All solvers failed. Last error: {last_error}"
        )
    
    async def solve_from_html(
        self,
        html: str,
        url: str,
        fallback: bool = True
    ) -> Optional[CaptchaSolution]:
        """
        Auto-detect and solve CAPTCHA from HTML content
        
        Args:
            html: Page HTML content
            url: Page URL
            fallback: If True, try other solvers if preferred fails
        
        Returns:
            CaptchaSolution if CAPTCHA detected and solved, None if no CAPTCHA
        """
        challenge = self.detect_captcha(html, url)
        if not challenge:
            return None
        
        return await self.solve(challenge, fallback=fallback)
    
    async def get_balances(self) -> Dict[str, float]:
        """Get balances for all configured solvers"""
        balances = {}
        for name, solver in self.solvers.items():
            try:
                balances[name] = await solver.get_balance()
            except Exception as e:
                logger.error(f"Failed to get {name} balance: {e}")
                balances[name] = -1
        return balances