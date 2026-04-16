import threading
import logging
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import AliasChoices, BaseModel, Field

from app.db import (
    MainSessionLocal,
    VectorSessionLocal,
    main_engine,
    vector_engine,
    ensure_main_constraints,
    ensure_vector_extension,
)
from app.models import MainBase, VectorBase
from app.queue import redis_queue
from app.storage_client import storage_client
from app.retrieve import retrieve
from app.ingest import ingest_document
from app.logging import setup_logging
from app.pipeline.embed import warmup_model
from app.config import settings

app = FastAPI(title="RAG Worker API")
worker_thread = None

setup_logging()
logger = logging.getLogger("rag-worker")


def get_main_db():
    db = MainSessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_vector_db():
    db = VectorSessionLocal()
    try:
        yield db
    finally:
        db.close()


class IngestPayload(BaseModel):
    jobId: str
    fileId: str
    bucketName: str
    minioKey: str = Field(
        validation_alias=AliasChoices("minioKey", "objectKey", "r2Key"),
    )


class RetrievePayload(BaseModel):
    query: str
    fileId: str
    top_k: int = 5


@app.on_event("startup")
def startup():
    # Ensure worker-owned tables exist in both databases.
    MainBase.metadata.create_all(bind=main_engine)
    ensure_main_constraints()
    ensure_vector_extension()
    VectorBase.metadata.create_all(bind=vector_engine)

    if settings.EMBED_LOAD_ON_STARTUP:
        warmup_model()
        logger.info("Embedding model warmed up")

    global worker_thread
    if not worker_thread or not worker_thread.is_alive():
        from app.worker import worker_loop
        worker_thread = threading.Thread(target=worker_loop, daemon=True, name="FileIngestionWorker")
        worker_thread.start()
        logger.info("Background ingestion worker started")

    if not redis_queue.health_check():
        logger.warning("Redis is unreachable at startup; worker will keep retrying in background")


@app.get("/health")
def health():
    storage_status = "ok" if storage_client.health_check() else "down"
    return {
        "redis": "ok" if redis_queue.health_check() else "down",
        "storage": storage_status,
        "r2": storage_status,
        "minio": storage_status,
        "worker": "running" if worker_thread and worker_thread.is_alive() else "stopped",
    }


@app.post("/ingest")
def ingest_api(
    payload: IngestPayload,
    main_db: Session = Depends(get_main_db),
    vector_db: Session = Depends(get_vector_db),
):
    try:
        ingest_document(
            main_db=main_db,
            vector_db=vector_db,
            job_id=payload.jobId,
            file_id=payload.fileId,
            bucket_name=payload.bucketName,
            object_key=payload.minioKey,
        )
        return {"status": "success"}
    except Exception as e:
        logger.error("Ingest failed", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/retrieve")
def retrieve_api(
    payload: RetrievePayload,
    main_db: Session = Depends(get_main_db),
    vector_db: Session = Depends(get_vector_db),
):
    try:
        rows = retrieve(main_db, vector_db, payload.query, payload.fileId, payload.top_k)
        return {"hits": rows}
    except Exception as e:
        logger.error("Retrieve failed", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
