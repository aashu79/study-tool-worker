import enum
from sqlalchemy import Column, Text, Integer, JSON, TIMESTAMP, ForeignKey, Enum as SQLEnum, func
from sqlalchemy.orm import declarative_base, relationship
from pgvector.sqlalchemy import Vector
from app.config import settings

MainBase = declarative_base()
VectorBase = declarative_base()


class ProcessingStatus(enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class File(MainBase):
    __tablename__ = "files"

    id = Column(Text, primary_key=True)
    processing_status = Column(SQLEnum(ProcessingStatus), default=ProcessingStatus.PENDING, name="processingStatus")
    error_message = Column(Text, name="errorMessage")
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now(), name="updatedAt")

    chunks = relationship("DocumentChunk", back_populates="file", cascade="all, delete-orphan")
    processing_jobs = relationship("FileProcessingJob", back_populates="file", cascade="all, delete-orphan")


class FileProcessingJob(MainBase):
    __tablename__ = "file_processing_jobs"

    id = Column(Text, primary_key=True)
    file_id = Column(Text, ForeignKey("files.id", ondelete="CASCADE"), nullable=False, name="fileId")
    status = Column(SQLEnum(ProcessingStatus), default=ProcessingStatus.PENDING)
    attempts = Column(Integer, default=0)
    error_message = Column(Text, name="errorMessage")
    started_at = Column(TIMESTAMP, name="startedAt")
    completed_at = Column(TIMESTAMP, name="completedAt")
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now(), name="updatedAt")

    file = relationship("File", back_populates="processing_jobs")


class DocumentChunk(MainBase):
    __tablename__ = "document_chunks"

    id = Column(Text, primary_key=True)
    file_id = Column(Text, ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True, name="fileId")
    chunk_index = Column(Integer, nullable=False, name="chunkIndex")
    page_start = Column(Integer, name="pageStart")
    page_end = Column(Integer, name="pageEnd")
    content = Column(Text, nullable=False)
    chunk_metadata = Column(JSON, default=dict, name="metadata")
    created_at = Column(TIMESTAMP, server_default=func.now(), name="createdAt")

    file = relationship("File", back_populates="chunks")

class VectorEmbedding(VectorBase):
    __tablename__ = "vector_embeddings"

    id = Column(Text, primary_key=True)
    chunk_id = Column(Text, nullable=False, index=True, name="chunkId")
    file_id = Column(Text, nullable=False, index=True, name="fileId")
    embedding = Column(Vector(settings.EMBED_DIM), nullable=False)
    embedding_dim = Column(Integer, default=settings.EMBED_DIM, name="embeddingDim")
    model_name = Column(Text, default=settings.EMBED_MODEL_NAME, name="modelName")
    created_at = Column(TIMESTAMP, server_default=func.now(), name="createdAt")
