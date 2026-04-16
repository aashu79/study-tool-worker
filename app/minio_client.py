from app.storage_client import storage_client

# Backward-compatible alias while callers transition away from MinIO naming.
minio_client = storage_client
