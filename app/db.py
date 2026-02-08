from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.config import settings


def _normalize_database_url(raw_url: str) -> str:
    """
    Accept backend/Prisma-style URLs (e.g. postgresql://...?...schema=public)
    and convert them to SQLAlchemy-compatible DSNs.
    """
    try:
        url = make_url(raw_url)
        query = dict(url.query)
        query.pop("schema", None)
        if query != dict(url.query):
            url = url.set(query=query)
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg2")
        # Keep credentials when rendering URL for engine creation.
        return url.render_as_string(hide_password=False)
    except Exception:
        return raw_url


main_engine = create_engine(_normalize_database_url(settings.DATABASE_URL), future=True, pool_pre_ping=True)
vector_engine = create_engine(_normalize_database_url(settings.VECTOR_DATABASE_URL), future=True, pool_pre_ping=True)

MainSessionLocal = sessionmaker(bind=main_engine, autoflush=False, autocommit=False, future=True)
VectorSessionLocal = sessionmaker(bind=vector_engine, autoflush=False, autocommit=False, future=True)

# Backward-compatible aliases.
engine = main_engine
SessionLocal = MainSessionLocal


def ensure_vector_extension() -> None:
    with vector_engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


def ensure_main_constraints() -> None:
    # Ensure chunks remain linked to existing files in main DB.
    with main_engine.begin() as conn:
        conn.execute(
            text(
                """
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1 FROM information_schema.tables
                        WHERE table_name = 'document_chunks'
                    ) AND EXISTS (
                        SELECT 1 FROM information_schema.tables
                        WHERE table_name = 'files'
                    ) AND NOT EXISTS (
                        SELECT 1
                        FROM pg_constraint
                        WHERE conname = 'document_chunks_fileId_fkey'
                          AND conrelid = 'document_chunks'::regclass
                    ) THEN
                        ALTER TABLE document_chunks
                        ADD CONSTRAINT "document_chunks_fileId_fkey"
                        FOREIGN KEY ("fileId") REFERENCES files(id) ON DELETE CASCADE;
                    END IF;
                END
                $$;
                """
            )
        )
