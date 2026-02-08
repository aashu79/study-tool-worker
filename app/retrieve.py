from sqlalchemy.orm import Session
from sqlalchemy import select
from app.models import VectorEmbedding, DocumentChunk
from app.pipeline.embed import embed_query
from app.config import settings


def retrieve(
    main_db: Session,
    vector_db: Session,
    query: str,
    file_id: str,
    top_k: int = 5,
):
    """
    Vector similarity search using pgvector cosine distance in vector DB,
    then chunk hydration from main DB.
    """
    top_k = max(1, int(top_k))
    query_vector = embed_query(query)
    if len(query_vector) != settings.EMBED_DIM:
        raise ValueError(
            f"Query embedding dimension mismatch: got {len(query_vector)}, expected {settings.EMBED_DIM}"
        )

    vector_stmt = (
        select(
            VectorEmbedding.chunk_id.label("chunkId"),
            (1 - VectorEmbedding.embedding.cosine_distance(query_vector)).label("similarity"),
        )
        .where(VectorEmbedding.file_id == file_id)
        .order_by(VectorEmbedding.embedding.cosine_distance(query_vector))
        .limit(top_k)
    )
    vector_rows = vector_db.execute(vector_stmt).fetchall()
    if not vector_rows:
        return []

    by_chunk_id = {
        row.chunkId: float(row.similarity)
        for row in vector_rows
    }
    ordered_chunk_ids = list(by_chunk_id.keys())

    chunk_stmt = select(
        DocumentChunk.id.label("chunkId"),
        DocumentChunk.file_id.label("fileId"),
        DocumentChunk.page_start.label("pageStart"),
        DocumentChunk.content.label("content"),
    ).where(
        DocumentChunk.file_id == file_id,
        DocumentChunk.id.in_(ordered_chunk_ids),
    )
    chunk_rows = main_db.execute(chunk_stmt).fetchall()
    chunks_by_id = {row.chunkId: row for row in chunk_rows}

    results = []
    for chunk_id in ordered_chunk_ids:
        chunk = chunks_by_id.get(chunk_id)
        if not chunk:
            continue
        results.append(
            {
                "chunkId": chunk.chunkId,
                "fileId": chunk.fileId,
                "pageStart": chunk.pageStart,
                "content": chunk.content,
                "similarity": by_chunk_id[chunk_id],
            }
        )
    return results
