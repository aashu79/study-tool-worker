import json
import logging
from datetime import datetime, timezone
import redis
from app.config import settings

logger = logging.getLogger("rag-worker")

class RedisQueue:
    def __init__(self):
        self.r = redis.from_url(settings.REDIS_URL, decode_responses=True)
        self.queue_key = settings.REDIS_QUEUE_KEY
        self.processing_prefix = settings.REDIS_PROCESSING_PREFIX
        self.processing_ttl_seconds = settings.REDIS_PROCESSING_TTL_SECONDS
        self.dead_letter_key = settings.REDIS_DEAD_LETTER_KEY

    def health_check(self) -> bool:
        try:
            return self.r.ping()
        except Exception:
            return False

    def enqueue(self, payload: dict):
        self.r.lpush(self.queue_key, json.dumps(payload))

    def dequeue_blocking(self, timeout_seconds: int = 5):
        try:
            item = self.r.brpop(self.queue_key, timeout=timeout_seconds)
        except Exception as exc:
            logger.warning("Redis dequeue failed: %s", exc)
            return None

        if not item:
            return None

        _, raw = item
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.error("Invalid JSON payload in queue, moving to dead-letter queue: %s", raw)
            self.push_dead_letter(raw, "Invalid JSON")
            return None

    def push_dead_letter(self, payload, reason: str):
        event = {
            "reason": reason,
            "payload": payload,
            "failedAt": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self.r.lpush(self.dead_letter_key, json.dumps(event))
        except Exception as exc:
            logger.error("Failed to push payload to dead-letter queue: %s", exc)

    def mark_processing(self, job_id: str, payload: dict):
        key = self.processing_prefix + job_id
        try:
            self.r.setex(key, self.processing_ttl_seconds, json.dumps(payload))
        except Exception as exc:
            logger.warning("Failed to mark job as processing (%s): %s", job_id, exc)

    def unmark_processing(self, job_id: str):
        try:
            self.r.delete(self.processing_prefix + job_id)
        except Exception as exc:
            logger.warning("Failed to unmark job processing (%s): %s", job_id, exc)

    def get_queue_length(self) -> int:
        try:
            return self.r.llen(self.queue_key)
        except Exception:
            return 0

    def get_processing_count(self) -> int:
        try:
            return sum(1 for _ in self.r.scan_iter(self.processing_prefix + "*"))
        except Exception:
            return 0

redis_queue = RedisQueue()
