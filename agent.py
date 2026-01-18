"""
Agentic & Question-Based Crawling
Smart crawler that autonomously decides depth, follows relevant links,
and stops when the goal is satisfied using LLM decision-making.
"""

import asyncio
import json
import logging
import re
import time
from enum import Enum
from typing import Optional, Dict, List, Any, Set, Callable, Tuple
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class CrawlStrategy(Enum):
    """Crawling strategies"""
    BREADTH_FIRST = "breadth_first"
    DEPTH_FIRST = "depth_first"
    PRIORITY_BASED = "priority_based"
    GOAL_DIRECTED = "goal_directed"


class GoalStatus(Enum):
    """Status of goal completion"""
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    PARTIALLY_COMPLETE = "partially_complete"
    COMPLETE = "complete"
    FAILED = "failed"


@dataclass
class CrawlGoal:
    """Defines a crawling goal/question"""
    query: str  # Natural language goal/question
    max_pages: int = 50
    max_depth: int = 5
    required_fields: List[str] = field(default_factory=list)
    stop_on_complete: bool = True
    min_confidence: float = 0.8
    
    # Constraints
    allowed_domains: List[str] = field(default_factory=list)
    blocked_patterns: List[str] = field(default_factory=list)
    required_patterns: List[str] = field(default_factory=list)
    
    # Time limits
    max_time_seconds: int = 600  # 10 minutes
    
    # Output preferences
    output_format: str = "json"  # json, markdown, csv


@dataclass
class PageAnalysis:
    """LLM analysis of a crawled page"""
    url: str
    relevance_score: float  # 0-1, how relevant to goal
    extracted_data: Dict[str, Any]
    suggested_links: List[str]  # Links worth following
    goal_progress: float  # 0-1, progress toward goal
    reasoning: str
    should_continue: bool


@dataclass
class CrawlState:
    """Current state of an agentic crawl"""
    goal: CrawlGoal
    status: GoalStatus = GoalStatus.NOT_STARTED
    
    # Progress tracking
    pages_crawled: int = 0
    current_depth: int = 0
    start_time: float = field(default_factory=time.time)
    
    # Data collection
    collected_data: List[Dict[str, Any]] = field(default_factory=list)
    visited_urls: Set[str] = field(default_factory=set)
    pending_urls: List[Tuple[str, int, float]] = field(default_factory=list)  # (url, depth, priority)
    
    # Analysis
    goal_completion: float = 0.0
    confidence: float = 0.0
    
    @property
    def elapsed_time(self) -> float:
        return time.time() - self.start_time
    
    @property
    def should_stop(self) -> bool:
        if self.status in [GoalStatus.COMPLETE, GoalStatus.FAILED]:
            return True
        if self.pages_crawled >= self.goal.max_pages:
            return True
        if self.elapsed_time >= self.goal.max_time_seconds:
            return True
        if self.goal.stop_on_complete and self.goal_completion >= self.goal.min_confidence:
            return True
        if not self.pending_urls and self.pages_crawled > 0:
            return True
        return False


class BaseLLMClient(ABC):
    """Base class for LLM clients"""
    
    @abstractmethod
    async def analyze_page(
        self,
        goal: CrawlGoal,
        url: str,
        content: str,
        links: List[str],
        current_data: List[Dict]
    ) -> PageAnalysis:
        """Analyze a page and decide next actions"""
        pass
    
    @abstractmethod
    async def synthesize_results(
        self,
        goal: CrawlGoal,
        collected_data: List[Dict]
    ) -> Dict[str, Any]:
        """Synthesize final results from collected data"""
        pass


class OpenAILLMClient(BaseLLMClient):
    """OpenAI-compatible LLM client for agentic crawling"""
    
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: Optional[str] = None,
        temperature: float = 0.3
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url or "https://api.openai.com/v1"
        self.temperature = temperature
        self._session = None
    
    async def _get_session(self):
        if self._session is None:
            import aiohttp
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def _chat(self, messages: List[Dict], response_format: Optional[Dict] = None) -> str:
        """Send chat completion request"""
        session = await self._get_session()
        
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        
        if response_format:
            payload["response_format"] = response_format
        
        async with session.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            },
            json=payload
        ) as response:
            data = await response.json()
            return data["choices"][0]["message"]["content"]
    
    async def analyze_page(
        self,
        goal: CrawlGoal,
        url: str,
        content: str,
        links: List[str],
        current_data: List[Dict]
    ) -> PageAnalysis:
        """Analyze a page using LLM"""
        
        # Truncate content if too long
        max_content_length = 8000
        if len(content) > max_content_length:
            content = content[:max_content_length] + "\n...[truncated]..."
        
        # Truncate links list
        max_links = 50
        links_sample = links[:max_links]
        
        system_prompt = """You are an intelligent web crawler assistant. Your job is to:
1. Analyze web page content to extract relevant information
2. Decide which links are worth following to achieve the goal
3. Assess progress toward the crawling goal

Always respond with valid JSON matching the required schema."""

        user_prompt = f"""CRAWLING GOAL: {goal.query}

REQUIRED FIELDS TO EXTRACT: {', '.join(goal.required_fields) if goal.required_fields else 'Any relevant information'}

CURRENT URL: {url}

PAGE CONTENT:
{content}

AVAILABLE LINKS ON PAGE:
{json.dumps(links_sample, indent=2)}

DATA COLLECTED SO FAR: {len(current_data)} items

Analyze this page and respond with JSON:
{{
    "relevance_score": <0-1 float, how relevant is this page to the goal>,
    "extracted_data": {{<any relevant data extracted from this page>}},
    "suggested_links": [<list of URLs worth following, max 10>],
    "goal_progress": <0-1 float, estimated progress toward completing the goal>,
    "reasoning": "<brief explanation of your analysis>",
    "should_continue": <true/false, should we continue crawling?>
}}"""

        try:
            response = await self._chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"}
            )
            
            result = json.loads(response)
            
            return PageAnalysis(
                url=url,
                relevance_score=float(result.get("relevance_score", 0)),
                extracted_data=result.get("extracted_data", {}),
                suggested_links=result.get("suggested_links", [])[:10],
                goal_progress=float(result.get("goal_progress", 0)),
                reasoning=result.get("reasoning", ""),
                should_continue=result.get("should_continue", True)
            )
            
        except Exception as e:
            logger.error(f"LLM analysis error: {e}")
            return PageAnalysis(
                url=url,
                relevance_score=0.5,
                extracted_data={},
                suggested_links=links[:5],
                goal_progress=0,
                reasoning=f"Error during analysis: {e}",
                should_continue=True
            )
    
    async def synthesize_results(
        self,
        goal: CrawlGoal,
        collected_data: List[Dict]
    ) -> Dict[str, Any]:
        """Synthesize final results from collected data"""
        
        system_prompt = """You are a data synthesis assistant. Your job is to:
1. Combine and deduplicate collected data
2. Format the results according to the original goal
3. Provide a summary and confidence assessment

Always respond with valid JSON."""

        user_prompt = f"""ORIGINAL GOAL: {goal.query}

REQUIRED FIELDS: {', '.join(goal.required_fields) if goal.required_fields else 'Any relevant information'}

COLLECTED DATA ({len(collected_data)} items):
{json.dumps(collected_data[:50], indent=2)}  # Limit to 50 items for context

Synthesize this data into a final result. Respond with JSON:
{{
    "summary": "<brief summary of findings>",
    "results": [<list of deduplicated, structured results>],
    "total_found": <number of unique items found>,
    "confidence": <0-1 float, confidence in completeness>,
    "missing_data": [<list of any data that couldn't be found>],
    "recommendations": "<any recommendations for better results>"
}}"""

        try:
            response = await self._chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"}
            )
            
            return json.loads(response)
            
        except Exception as e:
            logger.error(f"LLM synthesis error: {e}")
            return {
                "summary": f"Error during synthesis: {e}",
                "results": collected_data,
                "total_found": len(collected_data),
                "confidence": 0.5,
                "missing_data": [],
                "recommendations": "Manual review recommended"
            }
    
    async def close(self):
        """Close the HTTP session"""
        if self._session:
            await self._session.close()
            self._session = None


class LocalLLMClient(BaseLLMClient):
    """Local LLM client using Ollama"""
    
    def __init__(
        self,
        model: str = "llama3.2",
        base_url: str = "http://localhost:11434"
    ):
        self.model = model
        self.base_url = base_url
        self._session = None
    
    async def _get_session(self):
        if self._session is None:
            import aiohttp
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def _generate(self, prompt: str) -> str:
        """Generate response from Ollama"""
        session = await self._get_session()
        
        async with session.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "format": "json"
            }
        ) as response:
            data = await response.json()
            return data.get("response", "")
    
    async def analyze_page(
        self,
        goal: CrawlGoal,
        url: str,
        content: str,
        links: List[str],
        current_data: List[Dict]
    ) -> PageAnalysis:
        """Analyze a page using local LLM"""
        
        # Truncate for local models (smaller context)
        max_content_length = 4000
        if len(content) > max_content_length:
            content = content[:max_content_length] + "..."
        
        prompt = f"""Analyze this web page for the goal: {goal.query}

URL: {url}
Content: {content[:2000]}
Links available: {len(links)}

Respond with JSON:
{{"relevance_score": 0.0-1.0, "extracted_data": {{}}, "suggested_links": [], "goal_progress": 0.0-1.0, "reasoning": "", "should_continue": true}}"""

        try:
            response = await self._generate(prompt)
            result = json.loads(response)
            
            return PageAnalysis(
                url=url,
                relevance_score=float(result.get("relevance_score", 0.5)),
                extracted_data=result.get("extracted_data", {}),
                suggested_links=result.get("suggested_links", [])[:5],
                goal_progress=float(result.get("goal_progress", 0)),
                reasoning=result.get("reasoning", ""),
                should_continue=result.get("should_continue", True)
            )
        except Exception as e:
            logger.error(f"Local LLM error: {e}")
            return PageAnalysis(
                url=url,
                relevance_score=0.5,
                extracted_data={},
                suggested_links=links[:3],
                goal_progress=0,
                reasoning=str(e),
                should_continue=True
            )
    
    async def synthesize_results(
        self,
        goal: CrawlGoal,
        collected_data: List[Dict]
    ) -> Dict[str, Any]:
        """Synthesize results using local LLM"""
        
        prompt = f"""Synthesize these results for goal: {goal.query}

Data collected: {json.dumps(collected_data[:20], indent=2)}

Respond with JSON:
{{"summary": "", "results": [], "total_found": 0, "confidence": 0.0-1.0}}"""

        try:
            response = await self._generate(prompt)
            return json.loads(response)
        except Exception as e:
            return {
                "summary": str(e),
                "results": collected_data,
                "total_found": len(collected_data),
                "confidence": 0.5
            }
    
    async def close(self):
        if self._session:
            await self._session.close()
            self._session = None


class AgenticCrawler:
    """
    Intelligent crawler that autonomously navigates websites
    to achieve a specified goal using LLM decision-making.
    """
    
    def __init__(
        self,
        crawl4ai_url: str = "http://localhost:11235",
        llm_client: Optional[BaseLLMClient] = None,
        strategy: CrawlStrategy = CrawlStrategy.GOAL_DIRECTED
    ):
        self.crawl4ai_url = crawl4ai_url
        self.llm_client = llm_client
        self.strategy = strategy
        self._session = None
    
    async def __aenter__(self):
        import aiohttp
        self._session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._session:
            await self._session.close()
        if self.llm_client:
            await self.llm_client.close()
    
    async def _crawl_page(self, url: str) -> Tuple[str, List[str], Dict]:
        """Crawl a single page using Crawl4AI"""
        try:
            async with self._session.post(
                f"{self.crawl4ai_url}/crawl",
                json={"urls": [url], "priority": 10},
                headers={"Content-Type": "application/json"}
            ) as response:
                data = await response.json()
                
                if data.get("success") and data.get("results"):
                    result = data["results"][0]
                    content = result.get("markdown", {}).get("raw_markdown", "")
                    
                    # Extract links
                    links = []
                    internal = result.get("links", {}).get("internal", [])
                    external = result.get("links", {}).get("external", [])
                    
                    for link in internal + external:
                        if isinstance(link, dict):
                            links.append(link.get("href", ""))
                        else:
                            links.append(link)
                    
                    metadata = result.get("metadata", {})
                    
                    return content, links, metadata
                
                return "", [], {}
                
        except Exception as e:
            logger.error(f"Crawl error for {url}: {e}")
            return "", [], {}
    
    def _is_valid_url(self, url: str, goal: CrawlGoal, base_domain: str) -> bool:
        """Check if URL should be crawled"""
        try:
            parsed = urlparse(url)
            
            # Check domain restrictions
            if goal.allowed_domains:
                if not any(d in parsed.netloc for d in goal.allowed_domains):
                    return False
            
            # Check blocked patterns
            for pattern in goal.blocked_patterns:
                if re.search(pattern, url, re.IGNORECASE):
                    return False
            
            # Check required patterns
            if goal.required_patterns:
                if not any(re.search(p, url, re.IGNORECASE) for p in goal.required_patterns):
                    return False
            
            # Skip common non-content URLs
            skip_patterns = [
                r'\.(jpg|jpeg|png|gif|svg|ico|css|js|woff|woff2|ttf)$',
                r'(login|logout|signin|signout|register)',
                r'(facebook|twitter|linkedin|instagram)\.com',
                r'#',  # Anchor links
            ]
            for pattern in skip_patterns:
                if re.search(pattern, url, re.IGNORECASE):
                    return False
            
            return True
            
        except Exception:
            return False
    
    def _normalize_url(self, url: str, base_url: str) -> str:
        """Normalize and resolve relative URLs"""
        try:
            # Handle relative URLs
            if not url.startswith(('http://', 'https://')):
                url = urljoin(base_url, url)
            
            # Remove fragments
            parsed = urlparse(url)
            url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if parsed.query:
                url += f"?{parsed.query}"
            
            return url
        except Exception:
            return url
    
    async def crawl(
        self,
        start_url: str,
        goal: CrawlGoal,
        on_page_crawled: Optional[Callable[[str, PageAnalysis], None]] = None,
        on_progress: Optional[Callable[[CrawlState], None]] = None
    ) -> Dict[str, Any]:
        """
        Execute an agentic crawl to achieve the specified goal.
        
        Args:
            start_url: Starting URL for the crawl
            goal: CrawlGoal defining what to achieve
            on_page_crawled: Callback for each crawled page
            on_progress: Callback for progress updates
        
        Returns:
            Dictionary with synthesized results
        """
        if not self.llm_client:
            raise ValueError("LLM client required for agentic crawling")
        
        # Initialize state
        state = CrawlState(goal=goal)
        state.status = GoalStatus.IN_PROGRESS
        
        # Parse base domain
        base_domain = urlparse(start_url).netloc
        
        # Add start URL to pending
        state.pending_urls.append((start_url, 0, 1.0))
        
        logger.info(f"Starting agentic crawl for goal: {goal.query}")
        
        try:
            while not state.should_stop:
                # Get next URL to crawl
                if not state.pending_urls:
                    break
                
                # Sort by priority (highest first)
                state.pending_urls.sort(key=lambda x: x[2], reverse=True)
                url, depth, priority = state.pending_urls.pop(0)
                
                # Skip if already visited
                if url in state.visited_urls:
                    continue
                
                # Check depth limit
                if depth > goal.max_depth:
                    continue
                
                state.visited_urls.add(url)
                state.current_depth = depth
                
                logger.info(f"Crawling [{state.pages_crawled + 1}/{goal.max_pages}]: {url}")
                
                # Crawl the page
                content, links, metadata = await self._crawl_page(url)
                
                if not content:
                    logger.warning(f"No content from {url}")
                    continue
                
                state.pages_crawled += 1
                
                # Normalize and filter links
                valid_links = []
                for link in links:
                    normalized = self._normalize_url(link, url)
                    if (normalized not in state.visited_urls and 
                        self._is_valid_url(normalized, goal, base_domain)):
                        valid_links.append(normalized)
                
                # Analyze page with LLM
                analysis = await self.llm_client.analyze_page(
                    goal=goal,
                    url=url,
                    content=content,
                    links=valid_links,
                    current_data=state.collected_data
                )
                
                # Update state based on analysis
                if analysis.extracted_data:
                    state.collected_data.append({
                        "url": url,
                        "data": analysis.extracted_data,
                        "relevance": analysis.relevance_score
                    })
                
                state.goal_completion = max(state.goal_completion, analysis.goal_progress)
                state.confidence = analysis.relevance_score
                
                # Add suggested links to pending
                for suggested_url in analysis.suggested_links:
                    normalized = self._normalize_url(suggested_url, url)
                    if normalized not in state.visited_urls:
                        # Priority based on relevance
                        link_priority = analysis.relevance_score * 0.8
                        state.pending_urls.append((normalized, depth + 1, link_priority))
                
                # Callbacks
                if on_page_crawled:
                    on_page_crawled(url, analysis)
                if on_progress:
                    on_progress(state)
                
                # Check if goal is complete
                if not analysis.should_continue:
                    logger.info("LLM indicated goal is complete")
                    state.status = GoalStatus.COMPLETE
                    break
                
                # Small delay to be respectful
                await asyncio.sleep(0.5)
            
            # Determine final status
            if state.goal_completion >= goal.min_confidence:
                state.status = GoalStatus.COMPLETE
            elif state.collected_data:
                state.status = GoalStatus.PARTIALLY_COMPLETE
            else:
                state.status = GoalStatus.FAILED
            
            # Synthesize results
            logger.info(f"Synthesizing results from {len(state.collected_data)} items")
            final_results = await self.llm_client.synthesize_results(
                goal=goal,
                collected_data=state.collected_data
            )
            
            return {
                "status": state.status.value,
                "goal": goal.query,
                "pages_crawled": state.pages_crawled,
                "time_elapsed": state.elapsed_time,
                "goal_completion": state.goal_completion,
                "results": final_results,
                "raw_data": state.collected_data
            }
            
        except Exception as e:
            logger.error(f"Agentic crawl error: {e}")
            state.status = GoalStatus.FAILED
            return {
                "status": "failed",
                "error": str(e),
                "goal": goal.query,
                "pages_crawled": state.pages_crawled,
                "partial_data": state.collected_data
            }
    
    async def quick_answer(
        self,
        url: str,
        question: str
    ) -> Dict[str, Any]:
        """
        Quick single-page answer to a question.
        
        Args:
            url: URL to analyze
            question: Question to answer
        
        Returns:
            Answer dictionary
        """
        if not self.llm_client:
            raise ValueError("LLM client required")
        
        content, links, metadata = await self._crawl_page(url)
        
        if not content:
            return {"error": "Failed to crawl page", "url": url}
        
        goal = CrawlGoal(query=question, max_pages=1)
        
        analysis = await self.llm_client.analyze_page(
            goal=goal,
            url=url,
            content=content,
            links=links,
            current_data=[]
        )
        
        return {
            "url": url,
            "question": question,
            "answer": analysis.extracted_data,
            "relevance": analysis.relevance_score,
            "reasoning": analysis.reasoning
        }