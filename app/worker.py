import time
import logging
from app.queue import redis_queue
from app.db import MainSessionLocal, VectorSessionLocal
from app.ingest import ingest_document
from app.config import settings

logger = logging.getLogger("rag-worker")

def _normalize_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Queue payload must be a JSON object")

    normalized = {
        "jobId": payload.get("jobId") or payload.get("job_id"),
        "fileId": payload.get("fileId") or payload.get("file_id"),
        "bucketName": payload.get("bucketName") or payload.get("bucket_name"),
        "objectKey": (
            payload.get("objectKey")
            or payload.get("object_key")
            or payload.get("r2Key")
            or payload.get("r2_key")
            or payload.get("minioKey")
            or payload.get("minio_key")
        ),
    }
    missing = [k for k, v in normalized.items() if not v]
    if missing:
        raise ValueError(f"Missing required payload fields: {', '.join(missing)}")
    return normalized

def worker_loop():
    logger.info("Ingestion worker loop started")
    while True:
        payload = None
        try:
            payload = redis_queue.dequeue_blocking(
                timeout_seconds=settings.WORKER_BLOCK_TIMEOUT_SECONDS
            )
            if not payload:
                time.sleep(settings.WORKER_POLL_SECONDS)
                continue
            payload = _normalize_payload(payload)
        except Exception as exc:
            logger.error("Worker dequeue/validation error: %s", exc)
            if payload is not None:
                redis_queue.push_dead_letter(payload, f"Payload validation failed: {exc}")
            time.sleep(settings.WORKER_REDIS_RETRY_SECONDS)
            continue

        job_id = payload["jobId"]
        redis_queue.mark_processing(job_id, payload)

        main_db = MainSessionLocal()
        vector_db = VectorSessionLocal()
        try:
            logger.info("Processing ingest job %s for file %s", payload["jobId"], payload["fileId"])
            ingest_document(
                main_db=main_db,
                vector_db=vector_db,
                job_id=payload["jobId"],
                file_id=payload["fileId"],
                bucket_name=payload["bucketName"],
                object_key=payload["objectKey"],
            )
            logger.info("Completed ingest job %s", payload["jobId"])
        except Exception:
            # ingest_document already marks FAILED in DB.
            logger.exception("Ingest job failed for job %s", payload["jobId"])
        finally:
            main_db.close()
            vector_db.close()
            redis_queue.unmark_processing(job_id)
