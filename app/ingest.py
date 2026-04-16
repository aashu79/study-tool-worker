import os
import uuid
import math
import time
import logging
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url

from app.models import DocumentChunk, VectorEmbedding, File, FileProcessingJob, ProcessingStatus
from app.storage_client import storage_client
from app.pipeline.convert import convert_to_pdf
from app.pipeline.ocr import pdf_to_images, ocr_images
from app.pipeline.clean import clean_ocr_text
from app.pipeline.chunk import chunk_text
from app.pipeline.embed import embed_texts
from app.config import settings

logger = logging.getLogger("rag-worker")


def _safe_database_url(url: str) -> str:
    try:
        parsed = make_url(url)
        if parsed.password:
            parsed = parsed.set(password="***")
        return str(parsed)
    except Exception:
        return "<unparseable>"


def _require_existing_file(main_db: Session, file_id: str, job_id: str) -> File:
    max_wait = max(0, int(settings.FILE_LOOKUP_MAX_WAIT_SECONDS))
    poll = max(0.1, float(settings.FILE_LOOKUP_POLL_SECONDS))
    deadline = time.monotonic() + max_wait

    while True:
        file = main_db.query(File).filter(File.id == file_id).first()
        if file:
            return file
        if time.monotonic() >= deadline:
            break
        main_db.expire_all()
        time.sleep(poll)

    job_row = (
        main_db.query(FileProcessingJob.file_id)
        .filter(FileProcessingJob.id == job_id)
        .first()
    )
    job_exists = job_row is not None
    job_file_id = job_row[0] if job_row else None

    if job_file_id and job_file_id != file_id:
        raise RuntimeError(
            f"Payload fileId={file_id} does not match fileId={job_file_id} linked to jobId={job_id} in main DB. "
            f"Worker DATABASE_URL={_safe_database_url(settings.DATABASE_URL)}."
        )

    raise RuntimeError(
        f"File {file_id} was not found in the main database after waiting {max_wait}s. "
        f"Job {job_id} exists in this DB: {job_exists}. "
        f"Worker DATABASE_URL={_safe_database_url(settings.DATABASE_URL)}. "
        "Ensure backend writes files to this same database before sending ingest."
    )


def _delete_existing_chunks_and_vectors(main_db: Session, vector_db: Session, file_id: str) -> None:
    vector_db.query(VectorEmbedding).filter(
        VectorEmbedding.file_id == file_id
    ).delete(synchronize_session=False)

    main_db.query(DocumentChunk).filter(
        DocumentChunk.file_id == file_id
    ).delete(synchronize_session=False)


def ingest_document(
    main_db: Session,
    vector_db: Session,
    job_id: str,
    file_id: str,
    bucket_name: str,
    object_key: str,
):
    local_file_path = None
    pdf_path = None

    try:
        file = _require_existing_file(main_db, file_id, job_id)

        # Job -> PROCESSING
        job = main_db.query(FileProcessingJob).filter(FileProcessingJob.id == job_id).first()
        if job:
            job.status = ProcessingStatus.PROCESSING
            job.started_at = datetime.utcnow()
            job.attempts = (job.attempts or 0) + 1
            job.error_message = None
            main_db.commit()

        # File -> PROCESSING
        file.processing_status = ProcessingStatus.PROCESSING
        file.error_message = None
        main_db.commit()

        # Download
        logger.info(
            "Downloading source file for job %s from R2 bucket=%s key=%s",
            job_id,
            bucket_name,
            object_key,
        )
        local_file_path = storage_client.download_file(bucket_name, object_key)

        # Convert to PDF (any supported format)
        pdf_path = convert_to_pdf(local_file_path)

        # PDF -> images -> OCR pagewise
        pages = pdf_to_images(pdf_path)
        ocr_result = ocr_images(pages, lang=settings.OCR_LANG)

        all_chunks: list[str] = []
        meta: list[tuple[int, int, int]] = []

        for page_num, raw_text in ocr_result:
            cleaned = clean_ocr_text(raw_text)
            chunks = chunk_text(cleaned)

            for idx, c in enumerate(chunks):
                all_chunks.append(c)
                meta.append((page_num, page_num, idx))

        if not all_chunks:
            raise RuntimeError("No text extracted from document")

        # Embeddings
        embeddings = embed_texts(all_chunks)
        if len(embeddings) != len(all_chunks):
            raise RuntimeError("Embedding output count does not match chunk count")

        for idx, emb in enumerate(embeddings):
            if len(emb) != settings.EMBED_DIM:
                raise RuntimeError(
                    f"Embedding dimension mismatch at chunk {idx}: got {len(emb)}, expected {settings.EMBED_DIM}"
                )
            if not all(math.isfinite(float(x)) for x in emb):
                raise RuntimeError(f"Embedding contains non-finite values at chunk {idx}")

        # Re-ingest should replace stale vectors/chunks for the same file.
        _delete_existing_chunks_and_vectors(main_db, vector_db, file_id)

        # Store chunks in main DB, embeddings in vector DB.
        for i, (chunk_str, emb) in enumerate(zip(all_chunks, embeddings)):
            page_start, page_end, idx = meta[i]
            chunk_id = str(uuid.uuid4())

            main_db.add(
                DocumentChunk(
                    id=chunk_id,
                    file_id=file_id,
                    chunk_index=i,
                    page_start=page_start,
                    page_end=page_end,
                    content=chunk_str,
                    chunk_metadata={"page": page_start, "chunk_in_page": idx},
                )
            )

            vector_db.add(
                VectorEmbedding(
                    id=str(uuid.uuid4()),
                    chunk_id=chunk_id,
                    file_id=file_id,
                    embedding=[float(x) for x in emb],
                    embedding_dim=len(emb),
                    model_name=settings.EMBED_MODEL_NAME,
                )
            )

        # Flush first to fail fast before commits.
        main_db.flush()
        vector_db.flush()

        # Commit chunks first, then vectors. If vector commit fails, compensate by removing chunks.
        main_db.commit()
        try:
            vector_db.commit()
        except Exception:
            vector_db.rollback()
            logger.exception("Vector DB commit failed for file=%s; compensating by removing chunks", file_id)
            main_db.query(DocumentChunk).filter(DocumentChunk.file_id == file_id).delete(synchronize_session=False)
            main_db.commit()
            try:
                vector_db.query(VectorEmbedding).filter(
                    VectorEmbedding.file_id == file_id
                ).delete(synchronize_session=False)
                vector_db.commit()
            except Exception:
                vector_db.rollback()
                logger.exception("Failed to clean up vector rows for file=%s after commit failure", file_id)
            raise

        # success
        file = main_db.query(File).filter(File.id == file_id).first()
        if file:
            file.processing_status = ProcessingStatus.COMPLETED

        job = main_db.query(FileProcessingJob).filter(FileProcessingJob.id == job_id).first()
        if job:
            job.status = ProcessingStatus.COMPLETED
            job.completed_at = datetime.utcnow()

        main_db.commit()

    except Exception as e:
        logger.exception("Ingestion failed for job=%s file=%s", job_id, file_id)
        main_db.rollback()
        vector_db.rollback()

        file = main_db.query(File).filter(File.id == file_id).first()
        if file:
            file.processing_status = ProcessingStatus.FAILED
            file.error_message = str(e)

        job = main_db.query(FileProcessingJob).filter(FileProcessingJob.id == job_id).first()
        if job:
            job.status = ProcessingStatus.FAILED
            job.error_message = str(e)
            job.completed_at = datetime.utcnow()

        try:
            main_db.commit()
        except Exception:
            main_db.rollback()
            logger.exception("Failed to persist FAILED state for job=%s file=%s", job_id, file_id)
        raise

    finally:
        # cleanup temp files
        for p in {local_file_path, pdf_path}:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
