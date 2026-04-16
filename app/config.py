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

    # Cloudflare R2 (S3-compatible object storage)
    R2_ENDPOINT: str = "https://your-account-id.r2.cloudflarestorage.com"
    R2_ACCESS_KEY_ID: str = "your-access-key-id"
    R2_SECRET_ACCESS_KEY: str = "your-secret-access-key"
    R2_REGION: str = "auto"
    R2_HEALTHCHECK_BUCKET: str | None = None

    # Embeddings
    EMBED_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
    EMBED_DIM: int = 768
    EMBED_DEVICE: str = "cpu"
    EMBED_LOAD_ON_STARTUP: bool = True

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
