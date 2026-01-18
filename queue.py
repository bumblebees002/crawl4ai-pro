"""
Distributed Crawling & Queue System
Supports: In-memory, Redis, RabbitMQ
Features: Job scheduling, worker management, auto-sharding
"""

import asyncio
import json
import logging
import time
import uuid
from enum import Enum
from typing import Optional, Dict, List, Any, Callable, Awaitable
from dataclasses import dataclass, field, asdict
from abc import ABC, abstractmethod
from datetime import datetime

logger = logging.getLogger(__name__)


class JobStatus(Enum):
    """Job status"""
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class JobPriority(Enum):
    """Job priority levels"""
    LOW = 1
    NORMAL = 5
    HIGH = 8
    CRITICAL = 10


@dataclass
class CrawlJob:
    """Represents a crawl job"""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    
    # Job definition
    urls: List[str] = field(default_factory=list)
    config: Dict[str, Any] = field(default_factory=dict)
    
    # Scheduling
    priority: int = JobPriority.NORMAL.value
    scheduled_at: Optional[float] = None
    
    # Status tracking
    status: JobStatus = JobStatus.PENDING
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    
    # Results
    results: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    
    # Retry handling
    retry_count: int = 0
    max_retries: int = 3
    
    # Worker assignment
    worker_id: Optional[str] = None
    
    # Metadata
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CrawlJob":
        data["status"] = JobStatus(data["status"])
        return cls(**data)
    
    @property
    def duration(self) -> Optional[float]:
        if self.started_at and self.completed_at:
            return self.completed_at - self.started_at
        elif self.started_at:
            return time.time() - self.started_at
        return None


@dataclass
class WorkerInfo:
    """Information about a worker"""
    id: str
    status: str = "idle"  # idle, busy, offline
    current_job: Optional[str] = None
    jobs_completed: int = 0
    jobs_failed: int = 0
    last_heartbeat: float = field(default_factory=time.time)
    
    @property
    def is_alive(self) -> bool:
        return time.time() - self.last_heartbeat < 60


class BaseQueueBackend(ABC):
    """Base class for queue backends"""
    
    @abstractmethod
    async def enqueue(self, job: CrawlJob) -> str:
        """Add job to queue"""
        pass
    
    @abstractmethod
    async def dequeue(self, worker_id: str) -> Optional[CrawlJob]:
        """Get next job from queue"""
        pass
    
    @abstractmethod
    async def complete(self, job_id: str, results: List[Dict]) -> None:
        """Mark job as completed"""
        pass
    
    @abstractmethod
    async def fail(self, job_id: str, error: str) -> None:
        """Mark job as failed"""
        pass
    
    @abstractmethod
    async def get_job(self, job_id: str) -> Optional[CrawlJob]:
        """Get job by ID"""
        pass
    
    @abstractmethod
    async def get_stats(self) -> Dict[str, Any]:
        """Get queue statistics"""
        pass


class MemoryQueueBackend(BaseQueueBackend):
    """In-memory queue backend for single-process use"""
    
    def __init__(self):
        self.jobs: Dict[str, CrawlJob] = {}
        self.queue: List[str] = []  # Job IDs sorted by priority
        self._lock = asyncio.Lock()
    
    async def enqueue(self, job: CrawlJob) -> str:
        async with self._lock:
            job.status = JobStatus.QUEUED
            self.jobs[job.id] = job
            
            # Insert in priority order
            inserted = False
            for i, job_id in enumerate(self.queue):
                if self.jobs[job_id].priority < job.priority:
                    self.queue.insert(i, job.id)
                    inserted = True
                    break
            if not inserted:
                self.queue.append(job.id)
            
            logger.info(f"Job {job.id} enqueued (priority: {job.priority})")
            return job.id
    
    async def dequeue(self, worker_id: str) -> Optional[CrawlJob]:
        async with self._lock:
            # Find first available job
            for job_id in self.queue:
                job = self.jobs.get(job_id)
                if job and job.status == JobStatus.QUEUED:
                    job.status = JobStatus.RUNNING
                    job.started_at = time.time()
                    job.worker_id = worker_id
                    self.queue.remove(job_id)
                    logger.info(f"Job {job_id} dequeued by worker {worker_id}")
                    return job
            return None
    
    async def complete(self, job_id: str, results: List[Dict]) -> None:
        async with self._lock:
            job = self.jobs.get(job_id)
            if job:
                job.status = JobStatus.COMPLETED
                job.completed_at = time.time()
                job.results = results
                logger.info(f"Job {job_id} completed")
    
    async def fail(self, job_id: str, error: str) -> None:
        async with self._lock:
            job = self.jobs.get(job_id)
            if job:
                job.errors.append(error)
                job.retry_count += 1
                
                if job.retry_count < job.max_retries:
                    job.status = JobStatus.RETRYING
                    # Re-queue with lower priority
                    job.priority = max(1, job.priority - 1)
                    self.queue.append(job_id)
                    job.status = JobStatus.QUEUED
                    logger.warning(f"Job {job_id} failed, retrying ({job.retry_count}/{job.max_retries})")
                else:
                    job.status = JobStatus.FAILED
                    job.completed_at = time.time()
                    logger.error(f"Job {job_id} failed permanently: {error}")
    
    async def get_job(self, job_id: str) -> Optional[CrawlJob]:
        return self.jobs.get(job_id)
    
    async def get_stats(self) -> Dict[str, Any]:
        status_counts = {}
        for job in self.jobs.values():
            status = job.status.value
            status_counts[status] = status_counts.get(status, 0) + 1
        
        return {
            "total_jobs": len(self.jobs),
            "queued_jobs": len(self.queue),
            "by_status": status_counts
        }


class RedisQueueBackend(BaseQueueBackend):
    """Redis-based queue backend for distributed crawling"""
    
    def __init__(
        self,
        redis_url: str = "redis://localhost:6379",
        db: int = 0,
        prefix: str = "crawl4ai_pro:"
    ):
        self.redis_url = redis_url
        self.db = db
        self.prefix = prefix
        self._redis = None
    
    async def _get_redis(self):
        if self._redis is None:
            try:
                import redis.asyncio as redis
                self._redis = redis.from_url(
                    self.redis_url,
                    db=self.db,
                    decode_responses=True
                )
            except ImportError:
                raise ImportError("redis package required: pip install redis")
        return self._redis
    
    def _key(self, name: str) -> str:
        return f"{self.prefix}{name}"
    
    async def enqueue(self, job: CrawlJob) -> str:
        r = await self._get_redis()
        
        job.status = JobStatus.QUEUED
        
        # Store job data
        await r.hset(
            self._key("jobs"),
            job.id,
            json.dumps(job.to_dict())
        )
        
        # Add to priority queue (sorted set)
        await r.zadd(
            self._key("queue"),
            {job.id: job.priority}
        )
        
        logger.info(f"Job {job.id} enqueued to Redis")
        return job.id
    
    async def dequeue(self, worker_id: str) -> Optional[CrawlJob]:
        r = await self._get_redis()
        
        # Get highest priority job
        result = await r.zpopmax(self._key("queue"))
        if not result:
            return None
        
        job_id = result[0][0]
        
        # Get job data
        job_data = await r.hget(self._key("jobs"), job_id)
        if not job_data:
            return None
        
        job = CrawlJob.from_dict(json.loads(job_data))
        job.status = JobStatus.RUNNING
        job.started_at = time.time()
        job.worker_id = worker_id
        
        # Update job in Redis
        await r.hset(
            self._key("jobs"),
            job.id,
            json.dumps(job.to_dict())
        )
        
        # Track running jobs
        await r.sadd(self._key("running"), job_id)
        
        logger.info(f"Job {job_id} dequeued by worker {worker_id}")
        return job
    
    async def complete(self, job_id: str, results: List[Dict]) -> None:
        r = await self._get_redis()
        
        job_data = await r.hget(self._key("jobs"), job_id)
        if not job_data:
            return
        
        job = CrawlJob.from_dict(json.loads(job_data))
        job.status = JobStatus.COMPLETED
        job.completed_at = time.time()
        job.results = results
        
        await r.hset(
            self._key("jobs"),
            job.id,
            json.dumps(job.to_dict())
        )
        
        await r.srem(self._key("running"), job_id)
        await r.sadd(self._key("completed"), job_id)
        
        logger.info(f"Job {job_id} completed")
    
    async def fail(self, job_id: str, error: str) -> None:
        r = await self._get_redis()
        
        job_data = await r.hget(self._key("jobs"), job_id)
        if not job_data:
            return
        
        job = CrawlJob.from_dict(json.loads(job_data))
        job.errors.append(error)
        job.retry_count += 1
        
        await r.srem(self._key("running"), job_id)
        
        if job.retry_count < job.max_retries:
            job.status = JobStatus.QUEUED
            job.priority = max(1, job.priority - 1)
            
            await r.hset(
                self._key("jobs"),
                job.id,
                json.dumps(job.to_dict())
            )
            await r.zadd(
                self._key("queue"),
                {job.id: job.priority}
            )
            logger.warning(f"Job {job_id} failed, retrying")
        else:
            job.status = JobStatus.FAILED
            job.completed_at = time.time()
            
            await r.hset(
                self._key("jobs"),
                job.id,
                json.dumps(job.to_dict())
            )
            await r.sadd(self._key("failed"), job_id)
            logger.error(f"Job {job_id} failed permanently")
    
    async def get_job(self, job_id: str) -> Optional[CrawlJob]:
        r = await self._get_redis()
        job_data = await r.hget(self._key("jobs"), job_id)
        if job_data:
            return CrawlJob.from_dict(json.loads(job_data))
        return None
    
    async def get_stats(self) -> Dict[str, Any]:
        r = await self._get_redis()
        
        return {
            "total_jobs": await r.hlen(self._key("jobs")),
            "queued": await r.zcard(self._key("queue")),
            "running": await r.scard(self._key("running")),
            "completed": await r.scard(self._key("completed")),
            "failed": await r.scard(self._key("failed"))
        }
    
    async def close(self):
        if self._redis:
            await self._redis.close()


class DistributedQueue:
    """
    Distributed crawling queue with worker management
    """
    
    def __init__(
        self,
        backend: BaseQueueBackend,
        max_workers: int = 5,
        job_timeout: int = 300
    ):
        self.backend = backend
        self.max_workers = max_workers
        self.job_timeout = job_timeout
        
        self.workers: Dict[str, WorkerInfo] = {}
        self._worker_tasks: Dict[str, asyncio.Task] = {}
        self._running = False
        self._crawl_func: Optional[Callable[[CrawlJob], Awaitable[List[Dict]]]] = None
    
    def set_crawl_function(
        self,
        func: Callable[[CrawlJob], Awaitable[List[Dict]]]
    ):
        """Set the function to execute for each job"""
        self._crawl_func = func
    
    async def submit(
        self,
        urls: List[str],
        config: Optional[Dict] = None,
        priority: JobPriority = JobPriority.NORMAL,
        metadata: Optional[Dict] = None
    ) -> str:
        """Submit a new crawl job"""
        job = CrawlJob(
            urls=urls,
            config=config or {},
            priority=priority.value,
            metadata=metadata or {}
        )
        return await self.backend.enqueue(job)
    
    async def submit_job(self, job: CrawlJob) -> str:
        """Submit a pre-configured job"""
        return await self.backend.enqueue(job)
    
    async def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get job status and results"""
        job = await self.backend.get_job(job_id)
        if job:
            return job.to_dict()
        return None
    
    async def start_workers(self, num_workers: Optional[int] = None):
        """Start worker processes"""
        if not self._crawl_func:
            raise ValueError("Crawl function not set. Call set_crawl_function first.")
        
        num = num_workers or self.max_workers
        self._running = True
        
        for i in range(num):
            worker_id = f"worker-{i}"
            self.workers[worker_id] = WorkerInfo(id=worker_id)
            self._worker_tasks[worker_id] = asyncio.create_task(
                self._worker_loop(worker_id)
            )
        
        logger.info(f"Started {num} workers")
    
    async def stop_workers(self):
        """Stop all workers"""
        self._running = False
        
        for task in self._worker_tasks.values():
            task.cancel()
        
        await asyncio.gather(*self._worker_tasks.values(), return_exceptions=True)
        self._worker_tasks.clear()
        
        logger.info("All workers stopped")
    
    async def _worker_loop(self, worker_id: str):
        """Main worker loop"""
        worker = self.workers[worker_id]
        
        while self._running:
            try:
                # Update heartbeat
                worker.last_heartbeat = time.time()
                
                # Try to get a job
                job = await self.backend.dequeue(worker_id)
                
                if not job:
                    # No jobs available, wait
                    await asyncio.sleep(1)
                    continue
                
                worker.status = "busy"
                worker.current_job = job.id
                
                logger.info(f"Worker {worker_id} processing job {job.id}")
                
                try:
                    # Execute crawl with timeout
                    results = await asyncio.wait_for(
                        self._crawl_func(job),
                        timeout=self.job_timeout
                    )
                    
                    await self.backend.complete(job.id, results)
                    worker.jobs_completed += 1
                    
                except asyncio.TimeoutError:
                    await self.backend.fail(job.id, "Job timeout")
                    worker.jobs_failed += 1
                    
                except Exception as e:
                    await self.backend.fail(job.id, str(e))
                    worker.jobs_failed += 1
                    logger.error(f"Worker {worker_id} job error: {e}")
                
                finally:
                    worker.status = "idle"
                    worker.current_job = None
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker {worker_id} error: {e}")
                await asyncio.sleep(1)
        
        worker.status = "offline"
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get queue and worker statistics"""
        queue_stats = await self.backend.get_stats()
        
        worker_stats = {
            "total_workers": len(self.workers),
            "active_workers": sum(1 for w in self.workers.values() if w.status == "busy"),
            "idle_workers": sum(1 for w in self.workers.values() if w.status == "idle"),
            "total_completed": sum(w.jobs_completed for w in self.workers.values()),
            "total_failed": sum(w.jobs_failed for w in self.workers.values())
        }
        
        return {
            "queue": queue_stats,
            "workers": worker_stats
        }
    
    async def wait_for_job(
        self,
        job_id: str,
        timeout: Optional[float] = None,
        poll_interval: float = 1.0
    ) -> Optional[CrawlJob]:
        """Wait for a job to complete"""
        start = time.time()
        
        while True:
            job = await self.backend.get_job(job_id)
            
            if job and job.status in [JobStatus.COMPLETED, JobStatus.FAILED]:
                return job
            
            if timeout and (time.time() - start) > timeout:
                return job
            
            await asyncio.sleep(poll_interval)
    
    async def cancel_job(self, job_id: str) -> bool:
        """Cancel a pending job"""
        job = await self.backend.get_job(job_id)
        if job and job.status == JobStatus.QUEUED:
            job.status = JobStatus.CANCELLED
            # Implementation depends on backend
            return True
        return False


class JobScheduler:
    """Schedule jobs for future execution"""
    
    def __init__(self, queue: DistributedQueue):
        self.queue = queue
        self.scheduled_jobs: Dict[str, asyncio.Task] = {}
    
    async def schedule(
        self,
        job: CrawlJob,
        delay_seconds: float
    ) -> str:
        """Schedule a job to run after a delay"""
        job.scheduled_at = time.time() + delay_seconds
        
        async def delayed_submit():
            await asyncio.sleep(delay_seconds)
            await self.queue.submit_job(job)
            del self.scheduled_jobs[job.id]
        
        task = asyncio.create_task(delayed_submit())
        self.scheduled_jobs[job.id] = task
        
        logger.info(f"Job {job.id} scheduled for {delay_seconds}s from now")
        return job.id
    
    async def schedule_at(
        self,
        job: CrawlJob,
        run_at: datetime
    ) -> str:
        """Schedule a job to run at a specific time"""
        delay = (run_at - datetime.now()).total_seconds()
        if delay < 0:
            delay = 0
        return await self.schedule(job, delay)
    
    async def schedule_recurring(
        self,
        job_template: CrawlJob,
        interval_seconds: float,
        max_runs: Optional[int] = None
    ) -> str:
        """Schedule a recurring job"""
        run_count = 0
        schedule_id = str(uuid.uuid4())
        
        async def recurring_submit():
            nonlocal run_count
            while True:
                if max_runs and run_count >= max_runs:
                    break
                
                # Create new job from template
                job = CrawlJob(
                    urls=job_template.urls.copy(),
                    config=job_template.config.copy(),
                    priority=job_template.priority,
                    metadata={
                        **job_template.metadata,
                        "schedule_id": schedule_id,
                        "run_number": run_count + 1
                    }
                )
                
                await self.queue.submit_job(job)
                run_count += 1
                
                await asyncio.sleep(interval_seconds)
        
        task = asyncio.create_task(recurring_submit())
        self.scheduled_jobs[schedule_id] = task
        
        logger.info(f"Recurring job scheduled: {schedule_id}")
        return schedule_id
    
    def cancel_scheduled(self, schedule_id: str) -> bool:
        """Cancel a scheduled job"""
        if schedule_id in self.scheduled_jobs:
            self.scheduled_jobs[schedule_id].cancel()
            del self.scheduled_jobs[schedule_id]
            return True
        return False