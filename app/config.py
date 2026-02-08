from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Main Postgres DB (files, jobs, document chunks)
    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@postgres_app:5432/study_tool_app"

    # Vector Postgres DB (pgvector embeddings only)
    VECTOR_DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@postgres_vector:5432/study_tool_vector"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"
    REDIS_QUEUE_KEY: str = "file_ingest_queue"
    REDIS_PROCESSING_PREFIX: str = "file_ingest_processing:"
    REDIS_DEAD_LETTER_KEY: str = "file_ingest_queue_dead_letter"
    REDIS_PROCESSING_TTL_SECONDS: int = 3600

    # MinIO
    MINIO_ENDPOINT: str = "minio:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_SECURE: bool = False

    # Embeddings
    EMBED_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
    EMBED_DIM: int = 768

    # OCR
    OCR_LANG: str = "eng"
    PDF_DPI: int = 300

    # Worker behavior
    WORKER_POLL_SECONDS: float = 1.0
    WORKER_BLOCK_TIMEOUT_SECONDS: int = 5
    WORKER_REDIS_RETRY_SECONDS: float = 2.0
    FILE_LOOKUP_MAX_WAIT_SECONDS: int = 15
    FILE_LOOKUP_POLL_SECONDS: float = 0.5

settings = Settings()
